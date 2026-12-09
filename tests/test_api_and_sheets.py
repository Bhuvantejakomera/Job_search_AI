"""End-to-end tests for sheet_manager, auto_scrape_2days, find_contacts, and FastAPI backend."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import api.main as api_main  # noqa: E402
import auto_scrape_2days  # noqa: E402
import build_profile  # noqa: E402
import find_contacts  # noqa: E402
import generate_resume  # noqa: E402
import serpapi_budget  # noqa: E402
import sheet_manager  # noqa: E402


class JobSearchBackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.csv_path = base / "job_search_tracker.csv"
        self.excel_path = base / "exports" / "aiml_fresher_jobs.xlsx"
        self.store_path = base / "exports" / "contacts_cache.json"
        self.state_path = base / "job_scraper" / "seen_jobs.json"

    def _sample_hits(self) -> list[dict]:
        return [
            {
                "title": "Junior AI Engineer",
                "company": "Acme AI",
                "url": "https://www.linkedin.com/jobs/view/1234567890",
                "location": "Bengaluru, India",
                "portal": "LinkedIn",
                "source": "cli",
                "first_seen": "2026-12-08",
                "posted_date": "2026-12-07",
                "deadline": None,
                "fit": "high",
                "status": "new",
            },
            {
                "title": "ML Engineer Intern",
                "company": "Acme AI",
                "url": "https://freehire.me/jobs/acme-ai-ml-intern-999999",
                "location": "Remote, India",
                "portal": "Freehire",
                "source": "cli",
                "first_seen": "2026-12-08",
                "posted_date": "2026-12-08",
                "deadline": None,
                "fit": "high",
                "status": "new",
            },
        ]

    def test_scrape_dedup_and_excel_schema(self) -> None:
        # Ensure scraping NEVER triggers Hunter.io
        with patch.object(find_contacts, "query_hunter_domain_search") as mock_hunter:
            first = auto_scrape_2days.run_scrape(
                state_path=self.state_path,
                csv_path=self.csv_path,
                excel_path=self.excel_path,
                store_path=self.store_path,
                sync_sheets=False,
                precollected_hits=self._sample_hits(),
            )
            mock_hunter.assert_not_called()

        self.assertEqual(first["added_count"], 2)
        self.assertTrue(self.excel_path.is_file())

        # Second run with same hits must add 0 (deduplicated via seen_jobs + tracker)
        second = auto_scrape_2days.run_scrape(
            state_path=self.state_path,
            csv_path=self.csv_path,
            excel_path=self.excel_path,
            store_path=self.store_path,
            sync_sheets=False,
            precollected_hits=self._sample_hits(),
        )
        self.assertEqual(second["added_count"], 0)
        self.assertEqual(second["skipped"]["already_seen"], 2)

        # Verify exact Excel sheet names, exact column order, hyperlinks, and empty contacts
        wb = load_workbook(self.excel_path)
        self.assertEqual(wb.sheetnames, ["Jobs", "Contacts"])

        ws_jobs = wb["Jobs"]
        jobs_header = [ws_jobs.cell(row=1, column=c).value for c in range(1, 11)]
        self.assertEqual(
            jobs_header,
            [
                "Job Key",
                "Role",
                "Company",
                "Location",
                "Portal",
                "Posted Date",
                "Status",
                "Job Link",
                "Recruiters / Senior Employees",
                "Added On",
            ],
        )
        # Clickable hyperlink on Job Link (col 8) and EMPTY Recruiters column (col 9)
        link_cell = ws_jobs.cell(row=2, column=8)
        self.assertIsNotNone(link_cell.hyperlink)
        self.assertEqual(link_cell.hyperlink.target, "https://www.linkedin.com/jobs/view/1234567890")
        self.assertIn(ws_jobs.cell(row=2, column=9).value, ("", None))

        ws_contacts = wb["Contacts"]
        contacts_header = [ws_contacts.cell(row=1, column=c).value for c in range(1, 8)]
        self.assertEqual(
            contacts_header,
            ["Job Key", "Company", "Name", "Title", "Email", "Confidence", "Fetched On"],
        )

    def test_contact_fetcher_prioritization_and_domain_cache(self) -> None:
        auto_scrape_2days.run_scrape(
            state_path=self.state_path,
            csv_path=self.csv_path,
            excel_path=self.excel_path,
            store_path=self.store_path,
            sync_sheets=False,
            precollected_hits=self._sample_hits(),
        )
        jobs = sheet_manager.list_jobs(csv_path=self.csv_path, store_path=self.store_path)
        key1, key2 = jobs[0]["job_key"], jobs[1]["job_key"]

        fake_hunter_emails = [
            {"value": "sales@acmeai.com", "first_name": "Sam", "last_name": "Sales", "position": "Account Executive", "confidence": 99},
            {"value": "sr_ml@acmeai.com", "first_name": "Riya", "last_name": "Patel", "position": "Senior ML Engineer", "confidence": 92},
            {"value": "lead@acmeai.com", "first_name": "Arjun", "last_name": "Mehta", "position": "ML Lead", "confidence": 90},
            {"value": "em@acmeai.com", "first_name": "Kiran", "last_name": "Rao", "position": "Engineering Manager", "confidence": 88},
            {"value": "ta@acmeai.com", "first_name": "Neha", "last_name": "Sharma", "position": "Talent Acquisition Specialist", "confidence": 95},
            {"value": "hr@acmeai.com", "first_name": "Priya", "last_name": "Nair", "position": "HR Recruiter", "confidence": 91},
            {"value": "extra_ai@acmeai.com", "first_name": "Dev", "last_name": "Singh", "position": "Senior AI Engineer", "confidence": 85},
        ]

        with patch.object(find_contacts, "query_hunter_domain_search", return_value=fake_hunter_emails) as mock_hunter:
            res1 = find_contacts.fetch_contacts_for_job(
                key1,
                csv_path=self.csv_path,
                excel_path=self.excel_path,
                store_path=self.store_path,
                sync_sheets=False,
                api_key="test-key",
                serpapi_key="",
            )
            self.assertFalse(res1["cached"])
            self.assertEqual(mock_hunter.call_count, 1)
            # Capped at 5, Account Executive excluded, Recruiters/TA prioritized first
            self.assertEqual(len(res1["contacts"]), 5)
            emails_returned = [c["email"] for c in res1["contacts"]]
            self.assertNotIn("sales@acmeai.com", emails_returned)
            self.assertEqual(emails_returned[0], "ta@acmeai.com")
            self.assertEqual(emails_returned[1], "hr@acmeai.com")
            self.assertIn("Neha Sharma (Talent Acquisition Specialist) - ta@acmeai.com", res1["formatted"])

            # Second job at SAME company must reuse domain cache (0 extra Hunter API calls!)
            res2 = find_contacts.fetch_contacts_for_job(
                key2,
                csv_path=self.csv_path,
                excel_path=self.excel_path,
                store_path=self.store_path,
                sync_sheets=False,
                api_key="test-key",
                serpapi_key="",
            )
            self.assertTrue(res2["cached"])
            self.assertEqual(mock_hunter.call_count, 1)

        # Verify Excel updated both Jobs and Contacts tabs
        wb = load_workbook(self.excel_path)
        ws_jobs = wb["Jobs"]
        self.assertIn("ta@acmeai.com", ws_jobs.cell(row=2, column=9).value)
        self.assertIn("ta@acmeai.com", ws_jobs.cell(row=3, column=9).value)
        ws_contacts = wb["Contacts"]
        # 1 header + 5 contacts for key1 + 5 contacts for key2 = 11 rows
        self.assertEqual(ws_contacts.max_row, 11)

    def test_fastapi_endpoints_and_cors(self) -> None:
        auto_scrape_2days.run_scrape(
            state_path=self.state_path,
            csv_path=self.csv_path,
            excel_path=self.excel_path,
            store_path=self.store_path,
            sync_sheets=False,
            precollected_hits=self._sample_hits(),
        )

        orig_list_jobs = sheet_manager.list_jobs
        orig_update_status = sheet_manager.update_job_status
        orig_sync_excel = sheet_manager.sync_excel
        orig_run_scrape = auto_scrape_2days.run_scrape
        orig_fetch_contacts = find_contacts.fetch_contacts_for_job

        with (
            patch.object(api_main.sheet_manager, "prune_expired_jobs", return_value=0),
            patch.object(api_main.sheet_manager, "list_jobs", side_effect=lambda **kw: orig_list_jobs(csv_path=self.csv_path, store_path=self.store_path, **kw)),
            patch.object(api_main.sheet_manager, "update_job_status", side_effect=lambda jk, st: orig_update_status(jk, st, csv_path=self.csv_path, excel_path=self.excel_path, store_path=self.store_path, sync_sheets=False)),
            patch.object(api_main.sheet_manager, "sync_excel", side_effect=lambda **_kw: orig_sync_excel(csv_path=self.csv_path, excel_path=self.excel_path, store_path=self.store_path)),
            patch.object(api_main.auto_scrape_2days, "run_scrape", side_effect=lambda **kw: orig_run_scrape(state_path=self.state_path, csv_path=self.csv_path, excel_path=self.excel_path, store_path=self.store_path, sync_sheets=False, precollected_hits=[])),
            patch.object(api_main.find_contacts, "fetch_contacts_for_job", side_effect=lambda jk, **kw: orig_fetch_contacts(jk, csv_path=self.csv_path, excel_path=self.excel_path, store_path=self.store_path, sync_sheets=False, api_key="test-key", serpapi_key="", **kw)),
            patch.object(find_contacts, "query_hunter_domain_search", return_value=[{"value": "recruiter@acmeai.com", "first_name": "Asha", "last_name": "K", "position": "Technical Recruiter", "confidence": 94}]),
        ):
            client = TestClient(api_main.app)

            # 1. GET /api/jobs with CORS check
            r = client.get("/api/jobs", headers={"Origin": "http://localhost:3000"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.headers.get("access-control-allow-origin"), "http://localhost:3000")
            body = r.json()
            self.assertEqual(body["total"], 2)
            self.assertEqual(body["filtered"], 2)
            job_key = body["jobs"][0]["job_key"]

            # Filter by portal & search
            r_filt = client.get("/api/jobs", params={"portal": "LinkedIn", "search": "Junior"})
            self.assertEqual(r_filt.status_code, 200)
            self.assertEqual(r_filt.json()["filtered"], 1)

            # Sort: newest first vs oldest first vs most relevant
            r_newest = client.get("/api/jobs", params={"sort": "newest"})
            self.assertEqual(r_newest.status_code, 200)
            self.assertEqual(r_newest.json()["jobs"][0]["posted_date"], "2026-12-08")

            r_oldest = client.get("/api/jobs", params={"sort": "oldest"})
            self.assertEqual(r_oldest.status_code, 200)
            self.assertEqual(r_oldest.json()["jobs"][0]["posted_date"], "2026-12-07")

            r_rel = client.get("/api/jobs", params={"sort": "relevant"})
            self.assertEqual(r_rel.status_code, 200)
            scores = [j["relevance_score"] for j in r_rel.json()["jobs"]]
            self.assertEqual(scores, sorted(scores, reverse=True))

            # 2. PATCH /api/jobs/{job_key}
            r_patch = client.patch(f"/api/jobs/{job_key}", json={"status": "applied"})
            self.assertEqual(r_patch.status_code, 200)
            self.assertEqual(r_patch.json()["job"]["status"], "applied")

            r_status = client.get("/api/jobs", params={"status": "applied"})
            self.assertEqual(r_status.json()["filtered"], 1)

            # 3. POST /api/jobs/{job_key}/fetch-contacts
            r_contacts = client.post(f"/api/jobs/{job_key}/fetch-contacts")
            self.assertEqual(r_contacts.status_code, 200)
            c_body = r_contacts.json()
            self.assertEqual(c_body["contacts_count"], 1)
            self.assertEqual(c_body["contacts"][0]["email"], "recruiter@acmeai.com")

            # 4. POST /api/jobs/sync
            r_sync = client.post("/api/jobs/sync")
            self.assertEqual(r_sync.status_code, 200)
            self.assertIn("added_count", r_sync.json())

            # 5. GET /api/export/excel
            r_xlsx = client.get("/api/export/excel")
            self.assertEqual(r_xlsx.status_code, 200)
            self.assertIn("spreadsheetml.sheet", r_xlsx.headers.get("content-type", ""))
            self.assertTrue(len(r_xlsx.content) > 1000)

            # 6. GET /api/jobs/{job_key}/jd (on-demand JD inspection)
            with (
                patch.object(api_main.sheet_manager, "get_job_by_key", return_value=body["jobs"][0]),
                patch.object(api_main.generate_resume, "fetch_exact_jd", return_value={"description": "Looking for PyTorch and RAG engineer", "skills": ["pytorch"], "source": "linkedin_detail", "cached": False}),
            ):
                r_jd = client.get(f"/api/jobs/{job_key}/jd")
                self.assertEqual(r_jd.status_code, 200)
                jd_body = r_jd.json()
                self.assertEqual(jd_body["source"], "linkedin_detail")
                self.assertIn("PyTorch", jd_body["matched_keywords"])
                self.assertIn("RAG", jd_body["matched_keywords"])

    def test_generate_resume_strict_2_pages(self) -> None:
        auto_scrape_2days.run_scrape(
            state_path=self.state_path,
            csv_path=self.csv_path,
            excel_path=self.excel_path,
            store_path=self.store_path,
            sync_sheets=False,
            precollected_hits=self._sample_hits(),
        )
        jobs = sheet_manager.list_jobs(csv_path=self.csv_path, store_path=self.store_path)
        job_key = jobs[0]["job_key"]
        cv_out_dir = Path(self.tmp.name) / "cv"

        res = generate_resume.generate_resume_for_job(
            job_key,
            csv_path=self.csv_path,
            excel_path=self.excel_path,
            store_path=self.store_path,
            cv_dir=cv_out_dir,
            jd_cache_path=Path(self.tmp.name) / "jd_cache.json",
            sync_sheets=False,
            fetch_jd=False,
            use_ollama=False,
        )
        self.assertEqual(res["pages"], 2)
        self.assertTrue(Path(res["pdf_path"]).is_file())
        self.assertEqual(res["track"], "genai")
        self.assertEqual(res["tailor_mode"], "title_track")
        self.assertIsInstance(res["source_resumes"], list)

        # Verify Ollama tailoring path with mocked local Ollama response still enforces strict 2 pages
        active_profile = generate_resume.load_candidate_profile()
        sample_pkeys = list((active_profile.get("projects") or {}).keys())[:4]
        first_pkey = sample_pkeys[0]
        fake_ollama_json = json.dumps(
            {
                "summary": (
                    "AI and Machine Learning graduate specializing in PyTorch, RAG, FAISS vector retrieval, and LLM evaluation "
                    "for production AI applications. Experienced in building end-to-end generative AI pipelines, "
                    "multimodal vision-language models, and FastAPI backends."
                ),
                "project_keys": sample_pkeys,
                "project_bullets": {
                    first_pkey: [
                        "Built an empirical **RAG** evaluation benchmark over **10k+** queries using **Python, FAISS, Ollama, and dense embeddings**.",
                        "Engineered a hybrid **LLM-as-a-Judge** pipeline pairing cloud APIs with local **Ollama (Qwen 2.5)** fallback.",
                        "Implemented dense retrieval with **FAISS** and cross-encoder re-ranking tracked via a structured CLI.",
                    ]
                },
            }
        )
        with (
            patch.object(generate_resume, "fetch_exact_jd", return_value={"description": "Looking for Junior AI Engineer with PyTorch, RAG, FAISS, FastAPI, Python.", "skills": ["pytorch", "rag"], "source": "linkedin_detail", "cached": False}),
            patch.object(generate_resume, "detect_ollama_model", return_value="qwen2.5:14b"),
            patch.object(generate_resume.requests, "post") as mock_post,
        ):
            mock_post.return_value.ok = True
            mock_post.return_value.json.return_value = {"message": {"content": fake_ollama_json}}
            res_ollama = generate_resume.generate_resume_for_job(
                job_key,
                csv_path=self.csv_path,
                excel_path=self.excel_path,
                store_path=self.store_path,
                cv_dir=cv_out_dir,
                jd_cache_path=Path(self.tmp.name) / "jd_cache.json",
                sync_sheets=False,
                fetch_jd=True,
                use_ollama=True,
            )
            self.assertEqual(res_ollama["pages"], 2)
            self.assertEqual(res_ollama["tailor_mode"], "ollama")
            self.assertEqual(res_ollama["ollama_model"], "qwen2.5:14b")
            self.assertTrue(res_ollama["jd_fetched"])
            self.assertIn("PyTorch", res_ollama["matched_keywords"])
            self.assertIn("RAG", res_ollama["matched_keywords"])

    def test_job_expiry_after_5_days(self) -> None:
        from datetime import date

        today = date(2026, 12, 9)
        sheet_manager.upsert_jobs(
            [
                {
                    "job_key": "fresh_ai_role",
                    "role": "Junior AI Engineer",
                    "company": "FreshCorp",
                    "location": "Bengaluru",
                    "portal": "LinkedIn",
                    "posted_date": "2026-12-07",  # 2 days old -> 3 days left
                    "status": "new",
                    "job_link": "https://example.com/1",
                },
                {
                    "job_key": "expired_ai_role",
                    "role": "ML Intern",
                    "company": "OldCorp",
                    "location": "India",
                    "portal": "Freehire",
                    "posted_date": "2026-12-03",  # 6 days old -> expired!
                    "status": "new",
                    "job_link": "https://example.com/2",
                },
                {
                    "job_key": "applied_old_role",
                    "role": "AI Engineer",
                    "company": "AppliedCorp",
                    "location": "India",
                    "portal": "LinkedIn",
                    "posted_date": "2026-11-25",  # 14 days old, but Applied -> protected!
                    "status": "applied",
                    "job_link": "https://example.com/3",
                },
            ],
            csv_path=self.csv_path,
            excel_path=self.excel_path,
            store_path=self.store_path,
            sync_sheets=False,
        )

        pruned = sheet_manager.prune_expired_jobs(
            csv_path=self.csv_path,
            excel_path=self.excel_path,
            store_path=self.store_path,
            today=today,
            sync_sheets=False,
        )
        self.assertEqual(pruned, 1)

        active = sheet_manager.list_jobs(
            csv_path=self.csv_path,
            store_path=self.store_path,
            today=today,
        )
        active_keys = {j["job_key"] for j in active}
        self.assertIn("fresh_ai_role", active_keys)
        self.assertIn("applied_old_role", active_keys)
        self.assertNotIn("expired_ai_role", active_keys)

        fresh_job = next(j for j in active if j["job_key"] == "fresh_ai_role")
        self.assertEqual(fresh_job["days_remaining"], 3)

        # Verify separate list buckets: feed vs applications
        feed_only = sheet_manager.list_jobs(
            csv_path=self.csv_path,
            store_path=self.store_path,
            bucket="feed",
            today=today,
        )
        apps_only = sheet_manager.list_jobs(
            csv_path=self.csv_path,
            store_path=self.store_path,
            bucket="applications",
            today=today,
        )
        self.assertEqual([j["job_key"] for j in feed_only], ["fresh_ai_role"])
        self.assertEqual([j["job_key"] for j in apps_only], ["applied_old_role"])

    def test_serpapi_budget_cooldown_and_linkedin_contact_cache(self) -> None:
        from datetime import datetime, timezone

        usage_file = Path(self.tmp.name) / "serpapi_usage.json"
        t0 = datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc)

        with (
            patch.object(serpapi_budget, "load_dotenv"),
            patch.dict("os.environ", {"SERPAPI_KEY": "test-serp-key", "SERPAPI_MONTHLY_BUDGET": "2", "SERPAPI_JOB_COOLDOWN_HOURS": "6"}),
        ):
            ok1, _ = serpapi_budget.can_spend_credit("job_sync", usage_path=usage_file, now=t0)
            self.assertTrue(ok1)
            serpapi_budget.record_credit_spent("job_sync", usage_path=usage_file, now=t0)

            # 10 minutes later: blocked by 6-hour cooldown (conserves credits!)
            t1 = datetime(2026, 12, 9, 10, 10, tzinfo=timezone.utc)
            ok2, msg2 = serpapi_budget.can_spend_credit("job_sync", usage_path=usage_file, now=t1)
            self.assertFalse(ok2)
            self.assertIn("cooldown", msg2.lower())

            # Contact lookup still allowed (1 remaining credit out of budget=2)
            ok_c, _ = serpapi_budget.can_spend_credit("contact_lookup", usage_path=usage_file, now=t1)
            self.assertTrue(ok_c)
            serpapi_budget.record_credit_spent("contact_lookup", usage_path=usage_file, now=t1)

            # Budget exhausted (2/2) -> blocked!
            ok3, msg3 = serpapi_budget.can_spend_credit("contact_lookup", usage_path=usage_file, now=t1)
            self.assertFalse(ok3)
            self.assertIn("budget", msg3.lower())

        # Verify SerpAPI LinkedIn contact lookup caches across multiple jobs at same company
        auto_scrape_2days.run_scrape(
            state_path=self.state_path,
            csv_path=self.csv_path,
            excel_path=self.excel_path,
            store_path=self.store_path,
            sync_sheets=False,
            precollected_hits=self._sample_hits(),
        )
        jobs = sheet_manager.list_jobs(csv_path=self.csv_path, store_path=self.store_path)
        k1, k2 = jobs[0]["job_key"], jobs[1]["job_key"]

        fake_linkedin = [
            {
                "name": "Priya Nair",
                "title": "Technical Recruiter",
                "email": "",
                "linkedin_url": "https://in.linkedin.com/in/priya-nair",
                "source": "serpapi",
                "confidence": "LinkedIn",
            }
        ]
        with (
            patch.object(serpapi_budget, "can_spend_credit", return_value=(True, "ok")),
            patch.object(serpapi_budget, "record_credit_spent", return_value={"configured": True, "used": 1, "budget": 95, "remaining": 94}),
            patch.object(find_contacts, "query_serpapi_linkedin_contacts", return_value=fake_linkedin) as mock_serp,
        ):
            r1 = find_contacts.fetch_contacts_for_job(
                k1,
                csv_path=self.csv_path,
                excel_path=self.excel_path,
                store_path=self.store_path,
                sync_sheets=False,
                api_key="",
                serpapi_key="test-serp-key",
            )
            self.assertFalse(r1["cached"])
            self.assertEqual(r1["provider"], "serpapi")
            self.assertEqual(mock_serp.call_count, 1)
            self.assertIn("https://in.linkedin.com/in/priya-nair", r1["formatted"])

            # 2nd job at Acme AI reuses cache -> 0 extra SerpAPI credits!
            r2 = find_contacts.fetch_contacts_for_job(
                k2,
                csv_path=self.csv_path,
                excel_path=self.excel_path,
                store_path=self.store_path,
                sync_sheets=False,
                api_key="",
                serpapi_key="test-serp-key",
            )
            self.assertTrue(r2["cached"])
            self.assertEqual(mock_serp.call_count, 1)

    def test_hunter_fallback_only_when_serpapi_credits_exhausted(self) -> None:
        sheet_manager.upsert_jobs(
            [
                {
                    "job_key": "serp_ok_job",
                    "role": "AI Engineer",
                    "company": "AlphaLabs",
                    "location": "Bengaluru",
                    "portal": "LinkedIn",
                    "posted_date": "2026-12-08",
                    "status": "new",
                    "job_link": "https://alphalabs.ai/jobs/1",
                },
                {
                    "job_key": "serp_budget_over_job",
                    "role": "ML Intern",
                    "company": "BetaTech",
                    "location": "Hyderabad",
                    "portal": "LinkedIn",
                    "posted_date": "2026-12-08",
                    "status": "new",
                    "job_link": "https://betatech.io/jobs/2",
                },
                {
                    "job_key": "serp_429_job",
                    "role": "GenAI Engineer",
                    "company": "GammaCorp",
                    "location": "Pune",
                    "portal": "LinkedIn",
                    "posted_date": "2026-12-08",
                    "status": "new",
                    "job_link": "https://gammacorp.com/jobs/3",
                },
            ],
            csv_path=self.csv_path,
            excel_path=self.excel_path,
            store_path=self.store_path,
            sync_sheets=False,
        )

        usage_file = Path(self.tmp.name) / "serpapi_fallback_usage.json"
        fake_hunter = [
            {"value": "hr@company.com", "first_name": "Riya", "last_name": "Sen", "position": "Technical Recruiter", "confidence": 92}
        ]

        # 1. SerpAPI has 1 credit left: even if SerpAPI returns 0 hits, Hunter MUST NOT be called!
        with (
            patch.object(serpapi_budget, "load_dotenv"),
            patch.object(find_contacts, "load_dotenv"),
            patch.dict("os.environ", {"SERPAPI_MONTHLY_BUDGET": "1"}),
            patch.object(find_contacts, "query_serpapi_linkedin_contacts", return_value=[]) as mock_serp,
            patch.object(find_contacts, "query_hunter_domain_search", return_value=fake_hunter) as mock_hunter,
        ):
            r_serp = find_contacts.fetch_contacts_for_job(
                "serp_ok_job",
                csv_path=self.csv_path,
                excel_path=self.excel_path,
                store_path=self.store_path,
                usage_path=usage_file,
                sync_sheets=False,
                api_key="hunter-key",
                serpapi_key="serp-key",
            )
            self.assertEqual(r_serp["provider"], "serpapi")
            self.assertEqual(mock_serp.call_count, 1)
            self.assertEqual(mock_hunter.call_count, 0)

            # 2. Now SerpAPI local monthly budget is exhausted (1/1 used) -> Hunter fallback activates!
            r_fb = find_contacts.fetch_contacts_for_job(
                "serp_budget_over_job",
                csv_path=self.csv_path,
                excel_path=self.excel_path,
                store_path=self.store_path,
                usage_path=usage_file,
                sync_sheets=False,
                api_key="hunter-key",
                serpapi_key="serp-key",
            )
            self.assertEqual(r_fb["provider"], "hunter_fallback")
            self.assertIsNotNone(r_fb["fallback_reason"])
            self.assertEqual(mock_serp.call_count, 1)  # Did NOT call SerpAPI again
            self.assertEqual(mock_hunter.call_count, 1)
            self.assertEqual(r_fb["contacts"][0]["email"], "hr@company.com")

            # 3. Without HUNTER_API_KEY, exhausted SerpAPI raises 429 cleanly
            with self.assertRaises(find_contacts.ContactLookupError) as ctx:
                find_contacts.fetch_contacts_for_job(
                    "serp_429_job",
                    csv_path=self.csv_path,
                    excel_path=self.excel_path,
                    store_path=self.store_path,
                    usage_path=usage_file,
                    sync_sheets=False,
                    api_key="",
                    serpapi_key="serp-key",
                )
            self.assertEqual(ctx.exception.status_code, 429)

        # 4. Live SerpAPI 429 ("out of searches") also triggers Hunter fallback!
        usage_file_2 = Path(self.tmp.name) / "serpapi_fallback_usage_2.json"
        with (
            patch.object(serpapi_budget, "load_dotenv"),
            patch.object(find_contacts, "load_dotenv"),
            patch.dict("os.environ", {"SERPAPI_MONTHLY_BUDGET": "50"}),
            patch.object(
                find_contacts,
                "query_serpapi_linkedin_contacts",
                side_effect=find_contacts.ContactLookupError("SerpAPI credits exhausted: out of searches", status_code=429),
            ) as mock_serp_429,
            patch.object(find_contacts, "query_hunter_domain_search", return_value=fake_hunter) as mock_hunter_429,
        ):
            r_429_fb = find_contacts.fetch_contacts_for_job(
                "serp_429_job",
                csv_path=self.csv_path,
                excel_path=self.excel_path,
                store_path=self.store_path,
                usage_path=usage_file_2,
                sync_sheets=False,
                api_key="hunter-key",
                serpapi_key="serp-key",
            )
            self.assertEqual(r_429_fb["provider"], "hunter_fallback")
            self.assertEqual(mock_serp_429.call_count, 1)
            self.assertEqual(mock_hunter_429.call_count, 1)
            self.assertEqual(r_429_fb["contacts"][0]["email"], "hr@company.com")

    def test_turnkey_profile_builder_and_custom_search_preferences(self) -> None:
        # 1. Verify scan_all_resumes extracts text + contact hints from a user's CV
        cv_folder = Path(self.tmp.name) / "friend_cvs"
        cv_folder.mkdir(parents=True, exist_ok=True)
        (cv_folder / "ananya_resume.txt").write_text(
            "Ananya Verma\n"
            "+91 9876543210 | ananya.verma@example.com | linkedin.com/in/ananya-verma | github.com/ananyav\n"
            "B.Tech CSE - IIIT Hyderabad (2025)\n"
            "Skills: Python, FastAPI, React, TypeScript, PostgreSQL, Docker\n",
            encoding="utf-8",
        )
        scan = build_profile.scan_all_resumes(cv_folder)
        self.assertEqual(scan["files"], ["ananya_resume.txt"])
        self.assertEqual(scan["contact_hints"]["email"], "ananya.verma@example.com")
        self.assertEqual(scan["contact_hints"]["github_label"], "github.com/ananyav")

        # 2. Verify schema validation rejects placeholder name and accepts real profile
        example_prof = json.loads((ROOT / "cv" / "candidate_profile.example.json").read_text(encoding="utf-8"))
        self.assertTrue(any("YOUR FULL NAME" in e for e in build_profile.validate_profile_dict(example_prof)))

        friend_prof = json.loads(json.dumps(example_prof))
        friend_prof["identity"]["name"] = "ANANYA VERMA"
        friend_prof["experience_heading"] = "EXPERIENCE"
        self.assertEqual(build_profile.validate_profile_dict(friend_prof), [])

        # 3. Verify render_and_compile_master_cv compiles cleanly to 2 pages with canonical template
        out_tex = Path(self.tmp.name) / "main_friend.tex"
        compiled = build_profile.render_and_compile_master_cv(friend_prof, tex_path=out_tex)
        self.assertTrue(compiled["ok"])
        self.assertEqual(compiled["pages"], 2)
        tex_source = out_tex.read_text(encoding="utf-8")
        self.assertIn(r"\definecolor{navy}{HTML}{1B365D}", tex_source)
        self.assertIn(r"\section*{EXPERIENCE}", tex_source)
        self.assertIn("ANANYA VERMA", tex_source)

        # 4. Verify auto_scrape_2days respects custom non-AI/ML search_preferences
        sde_prefs = {"target_roles": ["Backend Engineer", "Full Stack Developer"], "exclude_senior": True}
        self.assertTrue(auto_scrape_2days._is_relevant_fresher_aiml("Junior Backend Engineer", sde_prefs))
        self.assertFalse(auto_scrape_2days._is_relevant_fresher_aiml("Senior Backend Engineer", sde_prefs))
        self.assertFalse(auto_scrape_2days._is_relevant_fresher_aiml("Account Executive", sde_prefs))


if __name__ == "__main__":
    unittest.main()
