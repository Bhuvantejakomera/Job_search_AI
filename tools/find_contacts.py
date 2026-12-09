#!/usr/bin/env python3
"""On-Demand Contact Fetcher using Hunter.io v2 Domain Search.

Triggered ONLY when explicitly called for a specific `job_key`.
- Filters & prioritizes Recruiter, Talent Acquisition, HR, Engineering Manager,
  ML Lead, and Senior AI/ML Engineer roles (max 5 contacts per company).
- Caches results by company domain so fetching contacts for another job at the
  same company reuses saved contacts without spending another API credit.
- Writes `Name (Title) - email` to the matching row's `Recruiters / Senior Employees`
  cell in `job_search_tracker.csv` and `exports/aiml_fresher_jobs.xlsx`, and appends
  structured rows to the `Contacts` sheet.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from rank_state import norm  # noqa: E402
import serpapi_budget  # noqa: E402
from sheet_manager import (  # noqa: E402
    CONTACTS_STORE_PATH,
    EXCEL_PATH,
    TRACKER_CSV,
    format_contacts_cell,
    get_job_by_key,
    load_contacts_store,
    save_job_contacts,
)

load_dotenv(ROOT / ".env")

HUNTER_DOMAIN_SEARCH_URL = "https://api.hunter.io/v2/domain-search"
SERPAPI_SEARCH_URL = "https://serpapi.com/search.json"
MAX_CONTACTS_PER_COMPANY = 5

# Job board / ATS hosts that must NOT be mistaken for the employer's own domain
_AGGREGATOR_DOMAINS = {
    "linkedin.com",
    "in.linkedin.com",
    "indeed.com",
    "in.indeed.com",
    "freehire.me",
    "naukri.com",
    "wellfound.com",
    "angel.co",
    "glassdoor.com",
    "glassdoor.co.in",
    "greenhouse.io",
    "boards.greenhouse.io",
    "job-boards.greenhouse.io",
    "lever.co",
    "jobs.lever.co",
    "ashbyhq.com",
    "jobs.ashbyhq.com",
    "workday.com",
    "myworkdayjobs.com",
    "smartrecruiters.com",
    "icims.com",
    "bamboohr.com",
    "workable.com",
    "apply.workable.com",
    "jobvite.com",
    "taleo.net",
    "workatastartup.com",
    "ycombinator.com",
    "internshala.com",
    "foundit.in",
    "instahyre.com",
    "cutshort.io",
}

_CORPORATE_SUFFIX_RE = re.compile(
    r"\b(pvt\.?|private|ltd\.?|limited|inc\.?|llc|corp\.?|corporation|india|group of industries|capabilities center|technologies|technology|solutions|services|labs|systems|software)\b",
    re.IGNORECASE,
)

_DOMAIN_IN_NAME_RE = re.compile(
    r"^([a-z0-9][a-z0-9-]*\.(?:ai|io|com|co|org|net|tech|dev|in|app|cloud))$",
    re.IGNORECASE,
)

# Priority tiers matching the requested target personas:
# Tier 0: Recruiter / Talent Acquisition / HR
# Tier 1: Engineering Manager / ML Lead
# Tier 2: Senior AI/ML Engineer
_ROLE_PRIORITY_PATTERNS: list[tuple[int, re.Pattern[str]]] = [
    (
        0,
        re.compile(
            r"\b(recruiter|recruiting|talent acquisition|talent partner|talent|human resources|\bhr\b|people ops|people operations|campus hiring|hiring manager)\b",
            re.IGNORECASE,
        ),
    ),
    (
        1,
        re.compile(
            r"\b(engineering manager|ml lead|ai lead|machine learning lead|head of ai|head of ml|head of machine learning|head of engineering|director of engineering|vp of engineering|vp engineering|tech lead|technical lead)\b",
            re.IGNORECASE,
        ),
    ),
    (
        2,
        re.compile(
            r"\b(senior ai|senior ml|senior machine learning|sr\.?\s*ai|sr\.?\s*ml|sr\.?\s*machine learning|staff ai|staff ml|principal ai|principal ml|lead ai|lead ml|senior data scientist|ai engineer|ml engineer|machine learning engineer)\b",
            re.IGNORECASE,
        ),
    ),
]


class ContactLookupError(Exception):
    """Raised when a job cannot be found or Hunter.io lookup fails."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _strip_www(host: str) -> str:
    h = (host or "").strip().lower()
    if h.startswith("www."):
        h = h[4:]
    return h


def _is_aggregator_host(host: str) -> bool:
    h = _strip_www(host)
    if not h:
        return True
    for agg in _AGGREGATOR_DOMAINS:
        if h == agg or h.endswith("." + agg):
            return True
    return False


def resolve_company_domain(
    company: str,
    job_link: str = "",
    *,
    explicit_domain: str | None = None,
    store: dict[str, Any] | None = None,
) -> str:
    """Resolve the best company domain for Hunter.io Domain Search."""
    if explicit_domain and explicit_domain.strip():
        d = explicit_domain.strip().lower()
        if "://" in d:
            d = urlsplit(d).hostname or d
        return _strip_www(d)

    # 1. Check if we already cached a domain for this normalized company name
    if store:
        target_company = norm(company)
        for dom, entry in store.get("by_domain", {}).items():
            if norm(entry.get("company")) == target_company and dom:
                return dom.strip().lower()

    # 2. Check if the company name itself is already a domain (e.g. SustainabilityEconomics.ai)
    compact_name = re.sub(r"\s+", "", (company or "").strip())
    if _DOMAIN_IN_NAME_RE.match(compact_name):
        return compact_name.lower()

    # 3. Check if the job posting URL itself is hosted on the company's own domain
    if job_link and job_link.startswith(("http://", "https://")):
        host = _strip_www(urlsplit(job_link).hostname or "")
        if host and not _is_aggregator_host(host):
            # Strip common career subdomains like careers.acme.com -> acme.com
            parts = host.split(".")
            if len(parts) >= 3 and parts[0] in ("careers", "jobs", "apply", "hire", "talent"):
                host = ".".join(parts[1:])
            return host

    # 4. Derive clean fallback domain from company name
    cleaned = _CORPORATE_SUFFIX_RE.sub(" ", company or "")
    slug = re.sub(r"[^a-z0-9]+", "", cleaned.lower())
    if not slug:
        slug = re.sub(r"[^a-z0-9]+", "", (company or "").lower())
    if not slug:
        raise ContactLookupError("Could not infer a domain for this company; pass `domain` explicitly.", 400)
    return f"{slug}.com"


def _role_priority(position: str, department: str = "") -> int | None:
    """Return priority tier (0=highest, 1, 2) if role matches target personas, else None."""
    text = f"{position or ''} {department or ''}".strip()
    if not text:
        return None
    for tier, pattern in _ROLE_PRIORITY_PATTERNS:
        if pattern.search(text):
            return tier
    # Also accept HR / executive / engineering departments with manager/lead/senior titles
    dept_lower = (department or "").strip().lower()
    if dept_lower in ("hr", "human resources", "recruiting", "talent"):
        return 0
    return None


def filter_and_prioritize_contacts(
    raw_emails: list[dict[str, Any]],
    *,
    max_contacts: int = MAX_CONTACTS_PER_COMPANY,
) -> list[dict[str, Any]]:
    """Filter and prioritize Hunter.io email entries into max 5 structured contacts."""
    scored: list[tuple[int, int, dict[str, Any]]] = []
    seen_emails: set[str] = set()

    for entry in raw_emails:
        if not isinstance(entry, dict):
            continue
        email = (entry.get("value") or entry.get("email") or "").strip()
        if not email or email.lower() in seen_emails:
            continue

        position = (entry.get("position") or entry.get("title") or "").strip()
        department = (entry.get("department") or "").strip()
        tier = _role_priority(position, department)
        if tier is None:
            continue

        first = (entry.get("first_name") or "").strip()
        last = (entry.get("last_name") or "").strip()
        full_name = f"{first} {last}".strip() or (entry.get("name") or "").strip() or email.split("@")[0]

        raw_conf = entry.get("confidence", 0)
        try:
            confidence = int(raw_conf)
        except (TypeError, ValueError):
            confidence = 0

        title = position or (department.title() if department else "Team Member")
        seen_emails.add(email.lower())
        scored.append(
            (
                tier,
                -confidence,
                {
                    "name": full_name,
                    "title": title,
                    "email": email,
                    "confidence": confidence,
                },
            )
        )

    scored.sort(key=lambda item: (item[0], item[1], item[2]["name"].lower()))
    return [item[2] for item in scored[:max_contacts]]


def query_hunter_domain_search(domain: str, api_key: str, *, timeout: int = 20) -> list[dict[str, Any]]:
    """Call Hunter.io v2 Domain Search endpoint for `domain`."""
    try:
        resp = requests.get(
            HUNTER_DOMAIN_SEARCH_URL,
            params={"domain": domain, "api_key": api_key},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise ContactLookupError(f"Hunter.io request failed: {exc}", status_code=502) from exc

    if resp.status_code == 401:
        raise ContactLookupError("Hunter.io rejected HUNTER_API_KEY (401 Unauthorized).", status_code=401)
    if resp.status_code == 429:
        raise ContactLookupError("Hunter.io rate limit or monthly credit quota reached (429).", status_code=429)
    if not resp.ok:
        detail = ""
        try:
            err_body = resp.json()
            errors = err_body.get("errors") or []
            if errors and isinstance(errors, list):
                detail = errors[0].get("details", "")
        except ValueError:
            detail = resp.text[:200]
        raise ContactLookupError(
            f"Hunter.io API error ({resp.status_code}): {detail or resp.reason}",
            status_code=502,
        )

    payload = resp.json()
    data = payload.get("data") or {}
    emails = data.get("emails") or []
    return emails if isinstance(emails, list) else []


def query_serpapi_linkedin_contacts(
    company: str,
    api_key: str,
    *,
    max_contacts: int = MAX_CONTACTS_PER_COMPANY,
    timeout: int = 20,
) -> list[dict[str, Any]]:
    """Run ONE targeted SerpAPI Google Search to find Recruiters / HR / EM / ML Leads on LinkedIn."""
    query = (
        f'site:linkedin.com/in "{company}" '
        '("Recruiter" OR "Talent Acquisition" OR "HR" OR "Engineering Manager" OR "ML Lead" OR "Senior AI" OR "Senior ML") '
        "India"
    )
    try:
        resp = requests.get(
            SERPAPI_SEARCH_URL,
            params={
                "engine": "google",
                "q": query,
                "gl": "in",
                "hl": "en",
                "num": "10",
                "api_key": api_key,
            },
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise ContactLookupError(f"SerpAPI request failed: {exc}", status_code=502) from exc

    if resp.status_code == 401:
        raise ContactLookupError("SerpAPI rejected SERPAPI_KEY (401 Unauthorized).", status_code=401)
    if resp.status_code == 429:
        raise ContactLookupError("SerpAPI rate limit or monthly search limit reached (429).", status_code=429)

    try:
        payload = resp.json()
    except ValueError:
        payload = {}

    serp_error = str(payload.get("error") or "").strip() if isinstance(payload, dict) else ""
    if serp_error and re.search(
        r"(run out of searches|out of searches|search limit|quota|exceeded|no searches left|credits)",
        serp_error,
        re.IGNORECASE,
    ):
        raise ContactLookupError(f"SerpAPI credits exhausted: {serp_error}", status_code=429)

    if not resp.ok:
        raise ContactLookupError(
            f"SerpAPI error ({resp.status_code}): {serp_error or resp.reason}",
            status_code=502,
        )

    organic = (payload.get("organic_results") if isinstance(payload, dict) else None) or []
    scored: list[tuple[int, dict[str, Any]]] = []
    seen_urls: set[str] = set()

    for item in organic:
        if not isinstance(item, dict):
            continue
        link = str(item.get("link") or "").strip()
        if "linkedin.com/in/" not in link.lower():
            continue
        clean_link = link.split("?")[0].rstrip("/")
        if clean_link.lower() in seen_urls:
            continue

        raw_title = str(item.get("title") or "").strip()
        raw_title = re.sub(r"\s*\|\s*LinkedIn.*$", "", raw_title, flags=re.IGNORECASE).strip()
        parts = [p.strip() for p in re.split(r"\s+[-–—]\s+", raw_title) if p.strip()]
        name = parts[0] if parts else "LinkedIn Profile"
        role_title = parts[1] if len(parts) >= 2 else ""
        snippet = str(item.get("snippet") or "")

        tier = _role_priority(role_title)
        if tier is None:
            tier = _role_priority(snippet)
        if tier is None:
            tier = 2  # Still matches targeted LinkedIn query for the company

        seen_urls.add(clean_link.lower())
        scored.append(
            (
                tier,
                {
                    "name": name,
                    "title": role_title or "Recruiter / Senior Team",
                    "email": "",
                    "linkedin_url": clean_link,
                    "source": "serpapi",
                    "confidence": "LinkedIn",
                },
            )
        )

    scored.sort(key=lambda pair: (pair[0], pair[1]["name"].lower()))
    return [pair[1] for pair in scored[:max_contacts]]


def fetch_contacts_for_job(
    job_key: str,
    *,
    domain: str | None = None,
    force_refresh: bool = False,
    csv_path: Path = TRACKER_CSV,
    excel_path: Path = EXCEL_PATH,
    store_path: Path = CONTACTS_STORE_PATH,
    usage_path: Path = serpapi_budget.USAGE_PATH,
    sync_sheets: bool = True,
    api_key: str | None = None,
    serpapi_key: str | None = None,
) -> dict[str, Any]:
    """On-demand contact fetcher for one specific `job_key`.

    - Checks domain/company cache first (0 credits for repeat jobs at the same company).
    - Uses SerpAPI (`SERPAPI_KEY`, 1 credit per company, budget-guarded) first when configured.
    - Activates Hunter.io (`HUNTER_API_KEY`) as a fallback ONLY when SerpAPI credits are
      exhausted (local monthly budget reached or SerpAPI returns 429 / out-of-searches),
      or when `SERPAPI_KEY` is not configured at all.
    """
    job = get_job_by_key(job_key, csv_path=csv_path, store_path=store_path)
    if job is None:
        raise ContactLookupError(f"Job not found for job_key='{job_key}'", status_code=404)

    store = load_contacts_store(store_path)
    resolved_domain = resolve_company_domain(
        job["company"],
        job.get("job_link", ""),
        explicit_domain=domain,
        store=store,
    )

    cached_entry = store.get("by_domain", {}).get(resolved_domain)
    provider_used = "cache"
    fallback_reason: str | None = None
    if cached_entry and not force_refresh:
        contacts = cached_entry.get("contacts", [])[:MAX_CONTACTS_PER_COMPANY]
        fetched_on = cached_entry.get("fetched_on") or date.today().isoformat()
        used_cache = True
    else:
        load_dotenv(ROOT / ".env", override=True)
        hunter_key = (api_key if api_key is not None else os.getenv("HUNTER_API_KEY") or "").strip()
        serp_key = (serpapi_key if serpapi_key is not None else os.getenv("SERPAPI_KEY") or "").strip()

        if not hunter_key and not serp_key:
            raise ContactLookupError(
                "Neither SERPAPI_KEY nor HUNTER_API_KEY is set in .env. Add SERPAPI_KEY (primary) and optionally HUNTER_API_KEY (fallback when SerpAPI credits are over).",
                status_code=400,
            )

        contacts = []
        serpapi_exhausted = False

        if serp_key:
            allowed, reason = serpapi_budget.can_spend_credit(
                "contact_lookup",
                usage_path=usage_path,
                has_api_key=True,
            )
            if allowed:
                try:
                    contacts = query_serpapi_linkedin_contacts(
                        job["company"],
                        serp_key,
                        max_contacts=MAX_CONTACTS_PER_COMPANY,
                    )
                    serpapi_budget.record_credit_spent("contact_lookup", usage_path=usage_path)
                    provider_used = "serpapi"
                except ContactLookupError as exc:
                    if exc.status_code == 429:
                        serpapi_exhausted = True
                        fallback_reason = str(exc)
                    else:
                        raise
            else:
                serpapi_exhausted = True
                fallback_reason = reason

        # Hunter.io fallback: activates ONLY when SerpAPI credits are over (or SERPAPI_KEY is unset)
        if serpapi_exhausted:
            if hunter_key:
                raw_emails = query_hunter_domain_search(resolved_domain, hunter_key)
                contacts = filter_and_prioritize_contacts(raw_emails, max_contacts=MAX_CONTACTS_PER_COMPANY)
                for c in contacts:
                    c["source"] = "hunter"
                provider_used = "hunter_fallback"
            else:
                raise ContactLookupError(
                    f"{fallback_reason} Add HUNTER_API_KEY to .env to enable automatic Hunter.io fallback.",
                    status_code=429,
                )
        elif not serp_key and hunter_key:
            raw_emails = query_hunter_domain_search(resolved_domain, hunter_key)
            contacts = filter_and_prioritize_contacts(raw_emails, max_contacts=MAX_CONTACTS_PER_COMPANY)
            for c in contacts:
                c["source"] = "hunter"
            provider_used = "hunter"

        fetched_on = date.today().isoformat()
        used_cache = False

    updated_job = save_job_contacts(
        job_key=job_key,
        company=job["company"],
        contacts=contacts,
        domain=resolved_domain,
        fetched_on=fetched_on,
        csv_path=csv_path,
        excel_path=excel_path,
        store_path=store_path,
        sync_sheets=sync_sheets,
    )

    formatted = format_contacts_cell(contacts, sep="; ")
    return {
        "job_key": job_key,
        "company": job["company"],
        "domain": resolved_domain,
        "provider": provider_used,
        "fallback_reason": fallback_reason,
        "cached": used_cache,
        "contacts_count": len(contacts),
        "contacts": contacts,
        "formatted": formatted,
        "fetched_on": fetched_on,
        "serpapi_usage": serpapi_budget.get_usage_summary(usage_path),
        "job": updated_job,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="On-demand Hunter.io contact fetcher for a single tracked job."
    )
    parser.add_argument("--job-key", required=True, help="Canonical Job Key from job_search_tracker.csv")
    parser.add_argument("--domain", help="Optional explicit company domain (e.g. company.com)")
    parser.add_argument("--force", action="store_true", help="Bypass cached domain contacts and re-query Hunter.io")
    parser.add_argument("--no-gsheets", action="store_true", help="Skip optional Google Sheets sync")
    args = parser.parse_args()

    try:
        result = fetch_contacts_for_job(
            args.job_key,
            domain=args.domain,
            force_refresh=args.force,
            sync_sheets=not args.no_gsheets,
        )
    except ContactLookupError as exc:
        print(json.dumps({"error": str(exc), "status_code": exc.status_code}), file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
