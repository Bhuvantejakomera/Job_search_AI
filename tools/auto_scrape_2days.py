#!/usr/bin/env python3
"""48-Hour Job Scraper for India AI/ML Fresher, Intern, and Junior Roles.

Runs `linkedin-search`, `freehire-search`, and `indeed-search` from `.agents/skills/`
with a 2-day window (`--jobage 2`), deduplicates via `tools/job_key.py` and
`tools/scrape_state.py`, and updates `job_search_tracker.csv` +
`exports/aiml_fresher_jobs.xlsx` (plus optional Google Sheets).

IMPORTANT: Leaves `Recruiters / Senior Employees` EMPTY by default and NEVER
calls any email API during job scraping.
"""

from __future__ import annotations

import argparse
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

load_dotenv(ROOT / ".env", override=True)

from job_key import make_key  # noqa: E402
from rank_state import STATE, TRACKER, load_state, save_state, tracker_pairs  # noqa: E402
from scrape_state import select as select_unseen  # noqa: E402
import serpapi_budget  # noqa: E402
from sheet_manager import CONTACTS_STORE_PATH, EXCEL_PATH, upsert_jobs  # noqa: E402

SKILLS_DIR = ROOT / ".agents" / "skills"
LINKEDIN_CLI = SKILLS_DIR / "linkedin-search" / "cli" / "src" / "cli.ts"
FREEHIRE_CLI = SKILLS_DIR / "freehire-search" / "cli" / "src" / "cli.ts"
INDEED_CLI = SKILLS_DIR / "indeed-search" / "cli" / "src" / "cli.ts"

_SENIOR_NOISE_RE = re.compile(
    r"\b(senior|sr\.?|staff|principal|lead|director|vp|vice president|head of|manager|architect|iii|iv|5\+|6\+|7\+|8\+|10\+)\b",
    re.IGNORECASE,
)
_JUNIOR_SIGNAL_RE = re.compile(
    r"\b(intern|internship|fresher|junior|jr\.?|trainee|graduate|entry[\s-]*level|associate|0[\s-]*[12]\s*(yrs?|years?))\b",
    re.IGNORECASE,
)
_AIML_SIGNAL_RE = re.compile(
    r"\b(ai|ml|machine learning|deep learning|gen\s*ai|generative ai|llm|nlp|computer vision|data scien|pytorch|rag|agent|reinforcement learning|vision transformer|applied scientist)\b",
    re.IGNORECASE,
)
_GLOBAL_OR_INDIA_LOC_RE = re.compile(
    r"\b(india|worldwide|anywhere|global|remote|apac|asia|international|bengaluru|bangalore|hyderabad|pune|mumbai|delhi|chennai|noida|gurgaon|gurugram)\b",
    re.IGNORECASE,
)
_RESTRICTED_OTHER_GEO_RE = re.compile(
    r"\b(us only|usa only|united states only|u\.s\. only|north america only|europe only|eu only|uk only|canada only|latam only|emea only|germany|poland|france|spain|brazil|mexico|australia only|united kingdom)\b",
    re.IGNORECASE,
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = re.sub(r"</?(p|br|li|div|h[1-6]|ul|ol)[^>]*>", "\n", raw, flags=re.IGNORECASE)
    text = _HTML_TAG_RE.sub(" ", text)
    text = html_lib.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()[:4500]


def _is_india_or_worldwide(location: str) -> bool:
    loc = (location or "").strip()
    if not loc:
        return True
    if _RESTRICTED_OTHER_GEO_RE.search(loc) and "india" not in loc.lower():
        return False
    return bool(_GLOBAL_OR_INDIA_LOC_RE.search(loc))


def _is_within_jobage(iso_date: str, jobage: int) -> bool:
    if not iso_date or not re.match(r"^\d{4}-\d{2}-\d{2}$", iso_date):
        return True
    try:
        posted = date.fromisoformat(iso_date)
    except ValueError:
        return True
    return (date.today() - posted).days <= max(jobage, 1)


def _iso_from_epoch_or_str(raw: Any, fallback: str) -> str:
    if raw is None or raw == "":
        return fallback
    if isinstance(raw, (int, float)) or (isinstance(raw, str) and raw.isdigit()):
        try:
            return datetime.fromtimestamp(int(raw), tz=timezone.utc).date().isoformat()
        except (OSError, ValueError, OverflowError):
            return fallback
    s = str(raw).strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        return s[:10]
    return fallback


def find_bun() -> str:
    """Locate the `bun` executable on PATH or standard install locations."""
    found = shutil.which("bun")
    if found:
        return found
    for candidate in (
        Path.home() / ".bun" / "bin" / "bun",
        Path("/usr/local/bin/bun"),
        Path("/opt/homebrew/bin/bun"),
    ):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    raise RuntimeError("Bun runtime not found. Install from https://bun.sh")


def _run_bun_cli(bun_bin: str, cli_path: Path, args: list[str], timeout: int = 45) -> tuple[list[dict[str, Any]], str | None]:
    """Execute one portal CLI and return `(results, warning_or_error)`."""
    if not cli_path.is_file():
        return [], f"CLI not found: {cli_path}"

    cmd = [bun_bin, "run", str(cli_path), *args]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return [], f"Timeout running {cli_path.parent.parent.parent.name}"
    except OSError as exc:
        return [], f"Failed to execute {cli_path.name}: {exc}"

    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    if proc.returncode != 0 and not stdout:
        return [], f"{cli_path.parent.parent.parent.name} exited {proc.returncode}: {stderr[:200]}"

    try:
        payload = json.loads(stdout) if stdout else {}
    except json.JSONDecodeError as exc:
        return [], f"Invalid JSON from {cli_path.parent.parent.parent.name}: {exc}"

    warning = None
    if isinstance(payload, dict):
        meta = payload.get("meta")
        if isinstance(meta, dict) and meta.get("warning"):
            warning = str(meta["warning"])
        results = payload.get("results", [])
    elif isinstance(payload, list):
        results = payload
    else:
        results = []

    return [r for r in results if isinstance(r, dict)], warning


def _load_search_preferences() -> dict[str, Any]:
    """Read optional `search_preferences` from `documents/cv/candidate_profile.json`."""
    prof_path = ROOT / "documents" / "cv" / "candidate_profile.json"
    if not prof_path.is_file():
        return {}
    try:
        data = json.loads(prof_path.read_text(encoding="utf-8"))
        prefs = data.get("search_preferences")
        return prefs if isinstance(prefs, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _build_role_signal_regex(prefs: dict[str, Any]) -> re.Pattern[str]:
    roles = [str(r).strip() for r in (prefs.get("target_roles") or []) if str(r).strip()]
    if not roles:
        return _AIML_SIGNAL_RE
    # Also include individual distinctive multi-letter terms from target_roles
    tokens: list[str] = []
    for role in roles:
        tokens.append(re.escape(role))
        for word in re.findall(r"[A-Za-z][A-Za-z0-9+#.-]{2,}", role):
            if word.lower() not in {"engineer", "developer", "intern", "junior", "fresher", "associate", "trainee", "graduate", "specialist", "analyst", "manager"}:
                tokens.append(re.escape(word))
    if not tokens:
        return _AIML_SIGNAL_RE
    return re.compile(r"\b(" + "|".join(dict.fromkeys(tokens)) + r")\b", re.IGNORECASE)


def _is_relevant_fresher_aiml(title: str, prefs: dict[str, Any] | None = None) -> bool:
    """Keep target-domain roles while filtering out senior-only titles when `exclude_senior` is enabled."""
    t = (title or "").strip()
    if not t:
        return False
    p = prefs or {}
    role_re = _build_role_signal_regex(p) if p.get("target_roles") else _AIML_SIGNAL_RE
    if not role_re.search(t):
        return False
    exclude_senior = p.get("exclude_senior", True)
    if not exclude_senior:
        return True
    # Allow if it explicitly mentions junior/intern/fresher, or if it has no senior markers
    if _JUNIOR_SIGNAL_RE.search(t):
        return True
    if _SENIOR_NOISE_RE.search(t):
        return False
    return True


def _estimate_fit(title: str, prefs: dict[str, Any] | None = None) -> str:
    t = (title or "").strip()
    p = prefs or {}
    role_re = _build_role_signal_regex(p) if p.get("target_roles") else _AIML_SIGNAL_RE
    if role_re.search(t) and _JUNIOR_SIGNAL_RE.search(t):
        return "high"
    if role_re.search(t):
        return "medium"
    return "low"


def _normalize_portal_hit(
    raw: dict[str, Any],
    portal: str,
    today: str,
    *,
    prefs: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    title = (raw.get("title") or "").strip()
    company = (raw.get("company") or "").strip()
    url = (raw.get("url") or "").strip()
    if not url and portal.lower() == "freehire":
        slug = (raw.get("id") or raw.get("public_slug") or "").strip()
        if slug:
            url = f"https://freehire.me/jobs/{slug}"
    if not title or not company or not url:
        return None
    if not _is_relevant_fresher_aiml(title, prefs):
        return None

    posted = (raw.get("date") or raw.get("posted_date") or today)
    if isinstance(posted, str) and len(posted) >= 10:
        posted = posted[:10]
    else:
        posted = today

    default_loc = str((prefs or {}).get("location") or "India").strip() or "India"
    location = (raw.get("location") or default_loc).strip() or default_loc
    return {
        "title": title,
        "company": company,
        "url": url,
        "location": location,
        "portal": portal,
        "source": "cli",
        "first_seen": today,
        "posted_date": posted,
        "deadline": None,
        "fit": _estimate_fit(title, prefs),
        "status": "new",
    }


def collect_public_api_jobs(jobage: int = 2) -> tuple[list[dict[str, Any]], dict[str, int], list[str], dict[str, dict[str, Any]]]:
    """Query free, official public JSON job APIs (Remotive, Himalayas, Jobicy, RemoteOK)
    filtered to India / Worldwide remote AI/ML fresher/junior/intern roles within `jobage` days."""
    today = date.today().isoformat()
    hits: list[dict[str, Any]] = []
    counts = {"Remotive": 0, "Himalayas": 0, "Jobicy": 0, "RemoteOK": 0}
    warnings: list[str] = []
    jd_prefill: dict[str, dict[str, Any]] = {}
    headers = {"User-Agent": "JobSearchAI/1.0"}

    def _add(portal: str, title: str, company: str, url: str, location: str, posted: str, desc_html: str = "", skills: list[str] | None = None) -> None:
        if not title or not company or not url:
            return
        if not _is_relevant_fresher_aiml(title):
            return
        if not _is_india_or_worldwide(location):
            return
        if not _is_within_jobage(posted, jobage):
            return
        hit = {
            "title": title.strip(),
            "company": company.strip(),
            "url": url.strip(),
            "location": (location or "Remote (Worldwide)").strip(),
            "portal": portal,
            "source": "cli",
            "first_seen": today,
            "posted_date": posted,
            "deadline": None,
            "fit": _estimate_fit(title),
            "status": "new",
        }
        hits.append(hit)
        counts[portal] += 1
        cleaned_desc = _strip_html(desc_html)
        if cleaned_desc:
            key = make_key(hit["company"], hit["title"], hit["url"])
            jd_prefill[key] = {
                "description": cleaned_desc,
                "skills": [str(s) for s in (skills or []) if s],
                "source": f"{portal.lower()}_api",
            }

    # 1. Remotive (official public JSON API)
    for q in ("AI", "machine learning"):
        try:
            r = requests.get(
                "https://remotive.com/api/remote-jobs",
                params={"search": q, "limit": 30},
                headers=headers,
                timeout=12,
            )
            if r.ok:
                for item in (r.json().get("jobs") or []):
                    _add(
                        "Remotive",
                        str(item.get("title") or ""),
                        str(item.get("company_name") or ""),
                        str(item.get("url") or ""),
                        str(item.get("candidate_required_location") or "Worldwide"),
                        _iso_from_epoch_or_str(item.get("publication_date"), today),
                        str(item.get("description") or ""),
                        item.get("tags") if isinstance(item.get("tags"), list) else [],
                    )
        except Exception as exc:
            warnings.append(f"[Remotive] {exc}")

    # 2. Himalayas (official public JSON API)
    try:
        r = requests.get(
            "https://himalayas.app/jobs/api",
            params={"limit": 50},
            headers=headers,
            timeout=12,
        )
        if r.ok:
            for item in (r.json().get("jobs") or []):
                locs = item.get("locationRestrictions")
                loc_str = ", ".join(locs) if isinstance(locs, list) and locs else "Remote (Worldwide)"
                _add(
                    "Himalayas",
                    str(item.get("title") or ""),
                    str(item.get("companyName") or ""),
                    str(item.get("applicationLink") or item.get("guid") or ""),
                    loc_str,
                    _iso_from_epoch_or_str(item.get("pubDate"), today),
                    str(item.get("description") or item.get("excerpt") or ""),
                    item.get("categories") if isinstance(item.get("categories"), list) else [],
                )
    except Exception as exc:
        warnings.append(f"[Himalayas] {exc}")

    # 3. Jobicy (official public JSON API)
    for tag in ("ai", "python", "data-science"):
        try:
            r = requests.get(
                "https://jobicy.com/api/v2/remote-jobs",
                params={"count": 30, "tag": tag},
                headers=headers,
                timeout=12,
            )
            if r.ok:
                for item in (r.json().get("jobs") or []):
                    _add(
                        "Jobicy",
                        str(item.get("jobTitle") or ""),
                        str(item.get("companyName") or ""),
                        str(item.get("url") or ""),
                        str(item.get("jobGeo") or "Worldwide"),
                        _iso_from_epoch_or_str(item.get("pubDate"), today),
                        str(item.get("jobDescription") or item.get("jobExcerpt") or ""),
                        item.get("jobIndustry") if isinstance(item.get("jobIndustry"), list) else [],
                    )
        except Exception as exc:
            warnings.append(f"[Jobicy] {exc}")

    # 4. RemoteOK (official public JSON API)
    try:
        r = requests.get("https://remoteok.com/api", headers=headers, timeout=12)
        if r.ok and isinstance(r.json(), list):
            for item in r.json():
                if not isinstance(item, dict) or not item.get("position"):
                    continue
                _add(
                    "RemoteOK",
                    str(item.get("position") or ""),
                    str(item.get("company") or ""),
                    str(item.get("url") or item.get("apply_url") or ""),
                    str(item.get("location") or "Worldwide"),
                    _iso_from_epoch_or_str(item.get("date") or item.get("epoch"), today),
                    str(item.get("description") or ""),
                    item.get("tags") if isinstance(item.get("tags"), list) else [],
                )
    except Exception as exc:
        warnings.append(f"[RemoteOK] {exc}")

    return hits, counts, warnings, jd_prefill


def collect_portal_jobs(
    jobage: int = 2,
    limit_per_query: int = 15,
    *,
    force_serpapi: bool = False,
    dry_run: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, int], list[str], dict[str, dict[str, Any]]]:
    """Query LinkedIn, Freehire, Indeed/SerpAPI CLIs + Remotive, Himalayas, Jobicy, RemoteOK public APIs.

    When SERPAPI_KEY is active (and RAPIDAPI_KEY is unset), spends AT MOST 1 SerpAPI credit
    per sync with a 6-hour cooldown guard to conserve the 100/month free quota.
    """
    load_dotenv(ROOT / ".env", override=True)
    prefs = _load_search_preferences()
    location = str(prefs.get("location") or "India").strip() or "India"
    country_code = str(prefs.get("country_code") or "IN").strip().upper() or "IN"
    target_roles = [str(r).strip() for r in (prefs.get("target_roles") or []) if str(r).strip()]
    seniority_terms = [str(s).strip() for s in (prefs.get("seniority_terms") or []) if str(s).strip()]
    freehire_category = str(prefs.get("freehire_category") or "ml_ai").strip()

    bun_bin = find_bun()
    today = date.today().isoformat()
    all_hits: list[dict[str, Any]] = []
    portal_counts: dict[str, int] = {
        "LinkedIn": 0,
        "Freehire": 0,
        "Indeed": 0,
        "Naukri": 0,
        "Internshala": 0,
        "Glassdoor": 0,
        "Remotive": 0,
        "Himalayas": 0,
        "Jobicy": 0,
        "RemoteOK": 0,
    }
    warnings: list[str] = []
    jd_prefill: dict[str, dict[str, Any]] = {}

    if target_roles:
        sen_clause = f" ({' OR '.join(seniority_terms)})" if seniority_terms else ""
        primary_group = " OR ".join(f'"{r}"' for r in target_roles[:2])
        secondary_group = " OR ".join(f'"{r}"' for r in target_roles[2:4]) or primary_group
        freehire_q = " OR ".join(target_roles[:4])
        serp_roles_clause = " OR ".join(f'"{r}"' for r in target_roles[:4])
        serpapi_q = f"{serp_roles_clause} {' '.join(seniority_terms[:3])}".strip()
        queries: list[tuple[str, Path, list[str]]] = [
            ("LinkedIn", LINKEDIN_CLI, ["search", "--location", location, "--query", f"{primary_group}{sen_clause}", "--jobage", str(jobage), "--page", "1", "--limit", str(limit_per_query), "--format", "json"]),
            ("LinkedIn", LINKEDIN_CLI, ["search", "--location", location, "--query", f"{primary_group}{sen_clause}", "--jobage", str(jobage), "--page", "2", "--limit", str(limit_per_query), "--format", "json"]),
            ("LinkedIn", LINKEDIN_CLI, ["search", "--location", location, "--query", f"{secondary_group}{sen_clause}", "--jobage", str(jobage), "--page", "1", "--limit", str(limit_per_query), "--format", "json"]),
            ("Freehire", FREEHIRE_CLI, ["search", "-q", freehire_q, "--country", country_code, "--jobage", str(jobage), "--limit", str(max(limit_per_query, 50)), "--no-description", "--format", "json"]),
        ]
        if freehire_category:
            queries.append(
                ("Freehire", FREEHIRE_CLI, ["search", "--category", freehire_category, "--country", country_code, "--jobage", str(jobage), "--limit", str(max(limit_per_query, 50)), "--no-description", "--format", "json"])
            )
    else:
        serpapi_q = '"AI Engineer" OR "Machine Learning" OR "Generative AI" OR "ML Intern" Fresher Junior Intern'
        queries = [
            # LinkedIn (10 results per page; pages 1-2 across 3 targeted India fresher/intern/junior AI/ML queries)
            (
                "LinkedIn",
                LINKEDIN_CLI,
                [
                    "search",
                    "--location",
                    "India",
                    "--query",
                    '"AI Engineer" OR "Machine Learning Engineer" (Fresher OR Intern OR Junior OR Associate)',
                    "--jobage",
                    str(jobage),
                    "--page",
                    "1",
                    "--limit",
                    str(limit_per_query),
                    "--format",
                    "json",
                ],
            ),
            (
                "LinkedIn",
                LINKEDIN_CLI,
                [
                    "search",
                    "--location",
                    "India",
                    "--query",
                    '"AI Engineer" OR "Machine Learning Engineer" (Fresher OR Intern OR Junior OR Associate)',
                    "--jobage",
                    str(jobage),
                    "--page",
                    "2",
                    "--limit",
                    str(limit_per_query),
                    "--format",
                    "json",
                ],
            ),
            (
                "LinkedIn",
                LINKEDIN_CLI,
                [
                    "search",
                    "--location",
                    "India",
                    "--query",
                    '"Generative AI" OR "LLM" (Intern OR Junior OR Fresher)',
                    "--jobage",
                    str(jobage),
                    "--page",
                    "1",
                    "--limit",
                    str(limit_per_query),
                    "--format",
                    "json",
                ],
            ),
            (
                "LinkedIn",
                LINKEDIN_CLI,
                [
                    "search",
                    "--location",
                    "India",
                    "--query",
                    '"Data Scientist" OR "Computer Vision" OR "NLP" (Intern OR Junior OR Fresher)',
                    "--jobage",
                    str(jobage),
                    "--page",
                    "1",
                    "--limit",
                    str(limit_per_query),
                    "--format",
                    "json",
                ],
            ),
            # Freehire (broad India ml_ai + AI/ML keyword queries; senior/lead/manager filtered out locally)
            (
                "Freehire",
                FREEHIRE_CLI,
                [
                    "search",
                    "--category",
                    "ml_ai",
                    "--country",
                    "IN",
                    "--jobage",
                    str(jobage),
                    "--limit",
                    str(max(limit_per_query, 50)),
                    "--no-description",
                    "--format",
                    "json",
                ],
            ),
            (
                "Freehire",
                FREEHIRE_CLI,
                [
                    "search",
                    "-q",
                    "AI OR ML OR Machine Learning OR GenAI OR LLM",
                    "--country",
                    "IN",
                    "--jobage",
                    str(jobage),
                    "--limit",
                    str(max(limit_per_query, 50)),
                    "--no-description",
                    "--format",
                    "json",
                ],
            ),
        ]

    # Credit-wise Indeed / Google Jobs query:
    # When using SERPAPI_KEY (without RAPIDAPI_KEY), run ONLY ONE combined high-yield query
    # and enforce the 6-hour cooldown + monthly safety budget so credits are never wasted!
    using_serpapi = bool((os.getenv("SERPAPI_KEY") or "").strip()) and not bool((os.getenv("RAPIDAPI_KEY") or "").strip())
    if using_serpapi:
        allowed, reason = serpapi_budget.can_spend_credit("job_sync", force=force_serpapi)
        if allowed:
            queries.append(
                (
                    "Indeed",
                    INDEED_CLI,
                    [
                        "search",
                        "--location",
                        location,
                        "--query",
                        serpapi_q,
                        "--jobage",
                        str(jobage),
                        "--limit",
                        "20",
                        "--format",
                        "json",
                    ],
                )
            )
        else:
            warnings.append(f"[SerpAPI] {reason}")
    else:
        queries.append(
            (
                "Indeed",
                INDEED_CLI,
                [
                    "search",
                    "--location",
                    location,
                    "--query",
                    serpapi_q if target_roles else "AI ML Engineer Fresher Intern Junior",
                    "--jobage",
                    str(jobage),
                    "--limit",
                    str(limit_per_query),
                    "--format",
                    "json",
                ],
            )
        )

    for portal_label, cli_path, cli_args in queries:
        raw_hits, warn = _run_bun_cli(bun_bin, cli_path, cli_args)
        if portal_label == "Indeed" and using_serpapi and not dry_run:
            serpapi_budget.record_credit_spent("job_sync")
        if warn:
            warnings.append(f"[{portal_label}] {warn}")
        for raw in raw_hits:
            # Tag SerpAPI/JSearch results with their real Indian publisher (Naukri, Indeed, Internshala, Glassdoor)
            effective_portal = (raw.get("publisher") or portal_label).strip() or portal_label
            norm_hit = _normalize_portal_hit(raw, effective_portal, today, prefs=prefs)
            if norm_hit:
                all_hits.append(norm_hit)
                portal_counts[effective_portal] = portal_counts.get(effective_portal, 0) + 1
                raw_desc = (raw.get("description") or "").strip()
                if raw_desc:
                    key = make_key(norm_hit["company"], norm_hit["title"], norm_hit["url"])
                    jd_prefill[key] = {
                        "description": raw_desc[:4500],
                        "skills": [],
                        "source": str(raw.get("via") or f"{effective_portal.lower()}_api"),
                    }

    # Merge official public JSON portals (Remotive, Himalayas, Jobicy, RemoteOK)
    api_hits, api_counts, api_warnings, api_jd_prefill = collect_public_api_jobs(jobage=jobage)
    all_hits.extend(api_hits)
    for k, v in api_counts.items():
        portal_counts[k] = portal_counts.get(k, 0) + v
    warnings.extend(api_warnings)
    jd_prefill.update(api_jd_prefill)

    return all_hits, portal_counts, warnings, jd_prefill


def run_scrape(
    *,
    jobage: int = 2,
    limit_per_query: int = 15,
    state_path: Path = STATE,
    csv_path: Path = TRACKER,
    excel_path: Path = EXCEL_PATH,
    store_path: Path = CONTACTS_STORE_PATH,
    dry_run: bool = False,
    force_serpapi: bool = False,
    sync_sheets: bool = True,
    precollected_hits: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run the 48-hour scrape, deduplicate via job_key/scrape_state, and update CSV + Excel.

    Never calls Hunter.io or any contact/email API.
    """
    jd_prefill: dict[str, dict[str, Any]] = {}
    if precollected_hits is not None:
        raw_jobs = precollected_hits
        portal_counts: dict[str, int] = {}
        for j in raw_jobs:
            p = j.get("portal") or "Unknown"
            portal_counts[p] = portal_counts.get(p, 0) + 1
        warnings: list[str] = []
    else:
        raw_jobs, portal_counts, warnings, jd_prefill = collect_portal_jobs(
            jobage=jobage,
            limit_per_query=limit_per_query,
            force_serpapi=force_serpapi,
            dry_run=dry_run,
        )

    if state_path.is_file():
        doc, seen = load_state(state_path)
    else:
        doc = {"seen": {}}
        seen = doc["seen"]

    existing_tracker = tracker_pairs(csv_path)
    selected, dedup_counts = select_unseen(raw_jobs, seen, existing_tracker, strict=False)

    added_keys: list[str] = []
    tracker_payload: list[dict[str, Any]] = []
    for job in selected:
        key = make_key(job["company"], job["title"], job["url"])
        if key in seen:
            dedup_counts["already_seen"] += 1
            continue
        if not dry_run:
            seen[key] = job
        added_keys.append(key)
        tracker_payload.append(
            {
                "job_key": key,
                "role": job["title"],
                "company": job["company"],
                "location": job.get("location", "India"),
                "portal": job.get("portal", ""),
                "posted_date": job.get("posted_date", date.today().isoformat()),
                "status": "new",
                "job_link": job["url"],
                "added_on": job.get("first_seen", date.today().isoformat()),
                # Strictly empty: contacts are ONLY fetched on demand via tools/find_contacts.py
                "recruiters_contacts": "",
            }
        )

    sheet_summary: dict[str, Any] = {}
    if not dry_run:
        if selected:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            save_state(state_path, doc)
        # Pre-populate exports/jd_cache.json for public API jobs that already included full JD text
        if jd_prefill and added_keys:
            jd_cache_file = excel_path.parent / "jd_cache.json"
            try:
                existing_jd = json.loads(jd_cache_file.read_text(encoding="utf-8")) if jd_cache_file.is_file() else {}
                if not isinstance(existing_jd, dict):
                    existing_jd = {}
                changed = False
                for k in added_keys:
                    if k in jd_prefill and k not in existing_jd:
                        existing_jd[k] = jd_prefill[k]
                        changed = True
                if changed:
                    jd_cache_file.parent.mkdir(parents=True, exist_ok=True)
                    jd_cache_file.write_text(json.dumps(existing_jd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            except OSError:
                pass
        sheet_summary = upsert_jobs(
            tracker_payload,
            csv_path=csv_path,
            excel_path=excel_path,
            store_path=store_path,
            sync_sheets=sync_sheets,
        )

    return {
        "added_count": len(tracker_payload) if dry_run else sheet_summary.get("added_count", 0),
        "added_keys": added_keys if dry_run else sheet_summary.get("added_keys", []),
        "fetched_raw": len(raw_jobs),
        "portal_counts": portal_counts,
        "skipped": {
            "already_seen": dedup_counts["already_seen"],
            "already_applied": dedup_counts["already_applied"],
            "repeated_in_batch": dedup_counts["repeated_in_batch"],
            "invalid": len(dedup_counts["invalid"]),
        },
        "warnings": warnings,
        "excel_path": sheet_summary.get("excel_path", str(excel_path)),
        "google_sheets": sheet_summary.get("google_sheets", {"synced": False, "reason": "dry_run"}),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Scrape India AI/ML fresher/intern/junior roles from the last 48 hours."
    )
    parser.add_argument("--jobage", type=int, default=2, help="Max age in days (default: 2).")
    parser.add_argument("--limit", type=int, default=15, help="Results limit per query (default: 15).")
    parser.add_argument("--dry-run", action="store_true", help="Do not write state, CSV, or Excel.")
    parser.add_argument("--no-gsheets", action="store_true", help="Skip optional Google Sheets sync.")
    args = parser.parse_args()

    result = run_scrape(
        jobage=args.jobage,
        limit_per_query=args.limit,
        dry_run=args.dry_run,
        sync_sheets=not args.no_gsheets,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
