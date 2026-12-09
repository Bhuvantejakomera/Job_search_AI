#!/usr/bin/env python3
"""Sheet & Data Manager for Job_search_AI.

Keeps `job_search_tracker.csv` as the canonical local store and automatically
syncs it to a formatted Excel workbook at `exports/aiml_fresher_jobs.xlsx`
with two sheets (`Jobs` and `Contacts`), plus optional mirroring to Google
Sheets via `gspread` when `GOOGLE_SHEETS_CREDS` and `GOOGLE_SHEET_ID` are set.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from job_key import make_key  # noqa: E402
from rank_state import norm  # noqa: E402

load_dotenv(ROOT / ".env")

TRACKER_CSV = ROOT / "job_search_tracker.csv"
EXPORTS_DIR = ROOT / "exports"
EXCEL_PATH = EXPORTS_DIR / "aiml_fresher_jobs.xlsx"
CONTACTS_STORE_PATH = EXPORTS_DIR / "contacts_cache.json"

# Exact Excel sheet schemas
JOBS_SHEET_NAME = "Jobs"
JOBS_COLUMNS = [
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
]

CONTACTS_SHEET_NAME = "Contacts"
CONTACTS_COLUMNS = [
    "Job Key",
    "Company",
    "Name",
    "Title",
    "Email",
    "Confidence",
    "Fetched On",
]

# Superset CSV schema preserving full backward compatibility with rank_state.py
# and existing /apply /outcome columns (`company`, `role`, `status`, `source`, etc.)
CSV_COLUMNS = [
    "job_key",
    "date",
    "company",
    "sector",
    "role",
    "role_type",
    "location",
    "channel",
    "posted_date",
    "status",
    "contact_person",
    "recruiters_contacts",
    "fit_rating",
    "notes",
    "cv_file",
    "cover_letter_file",
    "source",
    "deadline",
]

_STATUS_FILLS = {
    "new": "DBEAFE",         # light blue
    "shortlisted": "E0F2FE", # light sky
    "drafted": "FEF3C7",     # soft amber
    "applied": "E0E7FF",     # soft indigo
    "interview": "DCFCE7",   # soft green
    "interviewing": "DCFCE7",
    "offer": "BBF7D0",       # emerald tint
    "rejected": "FEE2E2",    # soft red
    "expired": "E2E8F0",     # muted slate
    "skipped": "F3F4F6",     # light gray
    "no_response": "F3F4F6",
    "withdrawn": "F3F4F6",
}

# Jobs automatically expire and disappear from the active dashboard after 5 days in the portal
JOB_EXPIRY_DAYS = 5
_PROTECTED_EXPIRY_STATUSES = {"applied", "interview", "interviewing", "offer"}


def _is_url(value: str) -> bool:
    v = (value or "").strip().lower()
    return v.startswith("http://") or v.startswith("https://")


def _clean_csv_cell(value: Any) -> str:
    """Sanitize strings written to CSV so no stray CR/LF breaks row boundaries."""
    if value is None:
        return ""
    return " ".join(str(value).replace("\r", " ").replace("\n", "; ").split()).strip()


def format_contact_entry(contact: dict[str, Any]) -> str:
    """Format one contact strictly as `Name (Title) - email_or_linkedin`."""
    name = (contact.get("name") or "").strip() or "Unknown"
    title = (contact.get("title") or "").strip()
    reach = (contact.get("email") or contact.get("linkedin_url") or "").strip()
    if title and reach:
        return f"{name} ({title}) - {reach}"
    if reach:
        return f"{name} - {reach}"
    if title:
        return f"{name} ({title})"
    return name


def format_contacts_cell(contacts: list[dict[str, Any]], sep: str = "; ") -> str:
    """Format a list of contacts for CSV (`; `) or Excel (`\\n`)."""
    entries = [
        format_contact_entry(c)
        for c in contacts
        if c.get("email") or c.get("linkedin_url") or c.get("name")
    ]
    return sep.join(entries)


def _normalize_csv_row(raw: dict[str, Any]) -> dict[str, str]:
    """Normalize a raw CSV DictReader row into the canonical CSV_COLUMNS shape."""
    company = (raw.get("company") or raw.get("Company") or "").strip()
    role = (raw.get("role") or raw.get("Role") or raw.get("title") or "").strip()
    source = (raw.get("source") or raw.get("Job Link") or raw.get("url") or "").strip()
    location = (raw.get("location") or raw.get("Location") or "").strip()
    if not location and source and not _is_url(source):
        location = source

    added_on = (raw.get("date") or raw.get("Added On") or raw.get("added_on") or date.today().isoformat()).strip()
    posted_date = (raw.get("posted_date") or raw.get("Posted Date") or added_on).strip()
    channel = (raw.get("channel") or raw.get("Portal") or raw.get("portal") or "").strip()
    status = (raw.get("status") or raw.get("Status") or "new").strip() or "new"

    job_key = (raw.get("job_key") or raw.get("Job Key") or "").strip()
    if not job_key and (company or role):
        job_key = make_key(company, role, source if _is_url(source) else "")

    # Never copy generic legacy `contact_person` (e.g. "Hiring Team") into recruiters_contacts
    recruiters = (
        raw.get("recruiters_contacts")
        or raw.get("Recruiters / Senior Employees")
        or ""
    ).strip()

    normalized: dict[str, str] = {col: "" for col in CSV_COLUMNS}
    normalized.update(
        {
            "job_key": job_key,
            "date": added_on,
            "company": company,
            "sector": (raw.get("sector") or "").strip(),
            "role": role,
            "role_type": (raw.get("role_type") or "").strip(),
            "location": location,
            "channel": channel,
            "posted_date": posted_date,
            "status": status,
            "contact_person": (raw.get("contact_person") or "").strip(),
            "recruiters_contacts": recruiters,
            "fit_rating": (raw.get("fit_rating") or "").strip(),
            "notes": (raw.get("notes") or "").strip(),
            "cv_file": (raw.get("cv_file") or "").strip(),
            "cover_letter_file": (raw.get("cover_letter_file") or "").strip(),
            "source": source,
            "deadline": (raw.get("deadline") or "").strip(),
        }
    )
    return normalized


_CORE_AIML_RE = re.compile(
    r"\b(generative ai|gen\s*ai|llm|rag|agentic|reinforcement learning|vision transformer|multimodal|machine learning engineer|ai engineer|ml engineer|deep learning|applied ai|nlp|computer vision|pytorch)\b",
    re.IGNORECASE,
)
_BROAD_AIML_RE = re.compile(
    r"\b(ai|ml|machine learning|data scien|artificial intelligence)\b",
    re.IGNORECASE,
)
_FRESHER_JUNIOR_RE = re.compile(
    r"\b(fresher|intern|internship|junior|jr\.?|trainee|graduate|entry[\s-]*level|associate|ai engineer i\b|scientist i\b|0[\s-]*[12]\s*(yrs?|years?))\b",
    re.IGNORECASE,
)
_NOISE_PENALTY_RE = re.compile(
    r"\b(trainer|tutor|faculty|artist|video creator|editor|sales|marketing|senior|sr\.?|lead|principal|staff|director|manager|architect)\b",
    re.IGNORECASE,
)


def compute_relevance_score(row: dict[str, str]) -> int:
    """Compute a deterministic 0-100 relevance score for AI/ML fresher/intern/junior roles."""
    fit_raw = (row.get("fit_rating") or "").strip()
    fit_match = re.search(r"(\d{1,3})", fit_raw)
    if fit_match:
        return max(0, min(100, int(fit_match.group(1))))

    role = (row.get("role") or "").strip()
    location = (row.get("location") or "").strip().lower()
    posted = (row.get("posted_date") or row.get("date") or "").strip()

    score = 40
    if _CORE_AIML_RE.search(role):
        score += 30
    elif _BROAD_AIML_RE.search(role):
        score += 18

    if _FRESHER_JUNIOR_RE.search(role):
        score += 20

    if any(tok in location for tok in ("india", "bengaluru", "bangalore", "hyderabad", "pune", "chennai", "mumbai", "delhi", "noida", "gurgaon", "gurugram", "remote")):
        score += 5

    # Small recency boost for jobs posted within 2-7 days
    if re.match(r"^\d{4}-\d{2}-\d{2}$", posted):
        try:
            age_days = (date.today() - date.fromisoformat(posted)).days
            if age_days <= 2:
                score += 5
            elif age_days <= 7:
                score += 2
        except ValueError:
            pass

    if _NOISE_PENALTY_RE.search(role) and not _FRESHER_JUNIOR_RE.search(role):
        score -= 30

    return max(0, min(100, score))


def resolve_resume_pdf_path(row: dict[str, str]) -> Path | None:
    """Return the existing compiled PDF path for a tracked job row, if present."""
    cv_file = (row.get("cv_file") or "").strip()
    candidates: list[Path] = []
    if cv_file:
        p = Path(cv_file)
        if not p.is_absolute():
            p = ROOT / p
        candidates.append(p.with_suffix(".pdf"))
    job_key = (row.get("job_key") or "").strip()
    if job_key:
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", job_key).strip("_")[:90]
        if slug:
            candidates.append(ROOT / "cv" / f"main_{slug}.pdf")
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def compute_expiry_info(
    row: dict[str, str],
    *,
    today: date | None = None,
    expiry_days: int = JOB_EXPIRY_DAYS,
) -> dict[str, Any]:
    """Compute whether a job has expired after `expiry_days` (default 5) in the portal.

    Active application stages (`applied`, `interview`, `offer`) are preserved and never auto-expired.
    """
    ref_day = today or date.today()
    status_lower = (row.get("status") or "new").strip().lower()
    if status_lower == "expired":
        return {"is_expired": True, "days_in_portal": expiry_days, "days_remaining": 0, "expires_on": ""}

    posted_raw = (row.get("posted_date") or row.get("date") or "").strip()[:10]
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", posted_raw):
        return {"is_expired": False, "days_in_portal": 0, "days_remaining": expiry_days, "expires_on": ""}

    try:
        posted_dt = date.fromisoformat(posted_raw)
    except ValueError:
        return {"is_expired": False, "days_in_portal": 0, "days_remaining": expiry_days, "expires_on": ""}

    days_in_portal = max(0, (ref_day - posted_dt).days)
    expires_on = (posted_dt + timedelta(days=expiry_days)).isoformat()
    days_remaining = max(0, expiry_days - days_in_portal)

    if status_lower in _PROTECTED_EXPIRY_STATUSES:
        return {
            "is_expired": False,
            "days_in_portal": days_in_portal,
            "days_remaining": days_remaining,
            "expires_on": expires_on,
        }

    return {
        "is_expired": days_in_portal >= expiry_days,
        "days_in_portal": days_in_portal,
        "days_remaining": days_remaining,
        "expires_on": expires_on,
    }


def prune_expired_jobs(
    csv_path: Path = TRACKER_CSV,
    excel_path: Path = EXCEL_PATH,
    store_path: Path = CONTACTS_STORE_PATH,
    *,
    expiry_days: int = JOB_EXPIRY_DAYS,
    today: date | None = None,
    sync_sheets: bool = False,
) -> int:
    """Mark jobs older than `expiry_days` (default 5) as `expired` so they disappear from active views.

    Only rewrites CSV/Excel if at least one row transitioned to `expired`.
    Returns the count of newly expired jobs.
    """
    rows = load_jobs_csv(csv_path)
    if not rows:
        return 0
    newly_expired = 0
    for row in rows:
        if (row.get("status") or "").strip().lower() == "expired":
            continue
        info = compute_expiry_info(row, today=today, expiry_days=expiry_days)
        if info["is_expired"]:
            row["status"] = "expired"
            newly_expired += 1

    if newly_expired > 0:
        save_jobs_csv(rows, csv_path)
        sync_excel(csv_path=csv_path, excel_path=excel_path, store_path=store_path)
        if sync_sheets:
            sync_google_sheets(csv_path=csv_path, store_path=store_path)
    return newly_expired


def _row_to_job_view(
    row: dict[str, str],
    contacts: list[dict[str, Any]] | None = None,
    *,
    today: date | None = None,
) -> dict[str, Any]:
    """Project a canonical CSV row to the public API / Jobs sheet representation."""
    source = (row.get("source") or "").strip()
    job_link = source if _is_url(source) else ""
    location = (row.get("location") or "").strip()
    if not location and source and not _is_url(source):
        location = source
    pdf_path = resolve_resume_pdf_path(row)
    expiry = compute_expiry_info(row, today=today)
    return {
        "job_key": row.get("job_key", ""),
        "role": row.get("role", ""),
        "company": row.get("company", ""),
        "location": location,
        "portal": row.get("channel", ""),
        "posted_date": row.get("posted_date") or row.get("date", ""),
        "status": row.get("status") or "new",
        "job_link": job_link,
        "recruiters_contacts": row.get("recruiters_contacts", ""),
        "added_on": row.get("date", ""),
        "relevance_score": compute_relevance_score(row),
        "days_remaining": expiry["days_remaining"],
        "expires_on": expiry["expires_on"],
        "is_expired": expiry["is_expired"],
        "cv_file": row.get("cv_file", ""),
        "has_resume": pdf_path is not None,
        "contacts": contacts if contacts is not None else [],
    }


def load_jobs_csv(csv_path: Path = TRACKER_CSV) -> list[dict[str, str]]:
    """Load and normalize all rows from `job_search_tracker.csv`."""
    if not csv_path.is_file():
        return []
    rows: list[dict[str, str]] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for raw in reader:
            if not any((v or "").strip() for v in raw.values() if v is not None):
                continue
            rows.append(_normalize_csv_row(raw))
    return rows


def save_jobs_csv(rows: list[dict[str, str]], csv_path: Path = TRACKER_CSV) -> Path:
    """Atomically write normalized rows to `job_search_tracker.csv`."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(csv_path.parent), prefix=".tracker.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
            writer.writeheader()
            for row in rows:
                norm_row = _normalize_csv_row(row)
                cleaned = {col: _clean_csv_cell(norm_row.get(col, "")) for col in CSV_COLUMNS}
                writer.writerow(cleaned)
        os.replace(tmp_name, csv_path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
    return csv_path


def load_contacts_store(store_path: Path = CONTACTS_STORE_PATH) -> dict[str, Any]:
    """Load the persisted contacts cache (`by_domain` and `rows`)."""
    default: dict[str, Any] = {"by_domain": {}, "rows": []}
    if not store_path.is_file():
        return default
    try:
        data = json.loads(store_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return default
        data.setdefault("by_domain", {})
        data.setdefault("rows", [])
        return data
    except (OSError, json.JSONDecodeError):
        return default


def save_contacts_store(store: dict[str, Any], store_path: Path = CONTACTS_STORE_PATH) -> Path:
    """Atomically save the contacts cache and Contacts sheet rows."""
    store_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(store_path.parent), prefix=".contacts.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(store, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp_name, store_path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
    return store_path


def _contacts_by_job_map(store: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in store.get("rows", []):
        jk = item.get("job_key")
        if jk:
            grouped.setdefault(jk, []).append(item)
    return grouped


def list_jobs(
    csv_path: Path = TRACKER_CSV,
    store_path: Path = CONTACTS_STORE_PATH,
    *,
    search: str | None = None,
    status: str | None = None,
    portal: str | None = None,
    sort: str = "newest",
    include_expired: bool = False,
    bucket: str | None = None,
    today: date | None = None,
) -> list[dict[str, Any]]:
    """Return all tracked jobs with saved contacts, optionally filtered and sorted.

    Jobs older than `JOB_EXPIRY_DAYS` (5 days) are automatically hidden unless
    `include_expired=True` or they are in a protected status (`applied`/`interview`/`offer`).
    `bucket` can be `"feed"` (un-applied discovery feed) or `"applications"` (`applied`/`interview`/`offer`).
    """
    rows = load_jobs_csv(csv_path)
    store = load_contacts_store(store_path)
    contacts_map = _contacts_by_job_map(store)

    q = (search or "").strip().lower()
    st = (status or "").strip().lower()
    pt = (portal or "").strip().lower()
    bkt = (bucket or "").strip().lower()

    results: list[dict[str, Any]] = []
    for row in rows:
        view = _row_to_job_view(row, contacts=contacts_map.get(row["job_key"], []), today=today)
        if not include_expired and view["is_expired"]:
            continue
        is_app = view["status"].strip().lower() in _PROTECTED_EXPIRY_STATUSES
        if bkt == "applications" and not is_app:
            continue
        if bkt == "feed" and is_app:
            continue
        if st and view["status"].strip().lower() != st:
            continue
        if pt and pt not in view["portal"].strip().lower():
            continue
        if q:
            haystack = " ".join(
                [
                    view["job_key"],
                    view["role"],
                    view["company"],
                    view["location"],
                    view["portal"],
                    view["recruiters_contacts"],
                ]
            ).lower()
            if q not in haystack:
                continue
        results.append(view)

    sort_mode = (sort or "newest").strip().lower()
    if sort_mode == "relevant":
        results.sort(
            key=lambda j: (
                int(j.get("relevance_score") or 0),
                j.get("posted_date") or "",
                j.get("added_on") or "",
            ),
            reverse=True,
        )
    elif sort_mode == "oldest":
        results.sort(
            key=lambda j: (
                j.get("posted_date") or "9999-99-99",
                j.get("added_on") or "9999-99-99",
                -int(j.get("relevance_score") or 0),
            )
        )
    else:
        # Default: newest first
        results.sort(
            key=lambda j: (
                j.get("posted_date") or "",
                j.get("added_on") or "",
                int(j.get("relevance_score") or 0),
            ),
            reverse=True,
        )

    return results


def get_job_by_key(
    job_key: str,
    csv_path: Path = TRACKER_CSV,
    store_path: Path = CONTACTS_STORE_PATH,
) -> dict[str, Any] | None:
    """Return a single job view by `job_key`, or None."""
    rows = load_jobs_csv(csv_path)
    store = load_contacts_store(store_path)
    contacts_map = _contacts_by_job_map(store)
    for row in rows:
        if row["job_key"] == job_key:
            return _row_to_job_view(row, contacts=contacts_map.get(job_key, []))
    return None


def sync_excel(
    csv_path: Path = TRACKER_CSV,
    excel_path: Path = EXCEL_PATH,
    store_path: Path = CONTACTS_STORE_PATH,
) -> Path:
    """Generate a formatted `exports/aiml_fresher_jobs.xlsx` with `Jobs` and `Contacts` tabs.

    Expired jobs (older than 5 days in the portal) are excluded from the active `Jobs` sheet.
    """
    all_rows = load_jobs_csv(csv_path)
    rows = [r for r in all_rows if not compute_expiry_info(r)["is_expired"]]
    store = load_contacts_store(store_path)
    contacts_map = _contacts_by_job_map(store)
    contact_rows: list[dict[str, Any]] = store.get("rows", [])

    wb = Workbook()

    # Shared styles
    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    body_font = Font(name="Calibri", size=10, color="0F172A")
    link_font = Font(name="Calibri", size=10, color="0563C1", underline="single")
    thin_side = Side(border_style="thin", color="CBD5E1")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    # --- Sheet 1: Jobs ---
    ws_jobs = wb.active
    ws_jobs.title = JOBS_SHEET_NAME
    ws_jobs.append(JOBS_COLUMNS)

    for col_idx in range(1, len(JOBS_COLUMNS) + 1):
        cell = ws_jobs.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = cell_border
    ws_jobs.row_dimensions[1].height = 26

    for row_idx, raw_row in enumerate(rows, start=2):
        view = _row_to_job_view(raw_row, contacts=contacts_map.get(raw_row["job_key"], []))
        # Render semicolon-separated contacts onto multiple lines in Excel for readability
        contacts_display = view["recruiters_contacts"]
        if contacts_display and "; " in contacts_display:
            contacts_display = contacts_display.replace("; ", "\n")

        values = [
            view["job_key"],
            view["role"],
            view["company"],
            view["location"],
            view["portal"],
            view["posted_date"],
            view["status"],
            view["job_link"],
            contacts_display,
            view["added_on"],
        ]
        ws_jobs.append(values)

        is_zebra = row_idx % 2 == 1
        status_color = _STATUS_FILLS.get(view["status"].strip().lower())
        line_count = max(1, contacts_display.count("\n") + 1) if contacts_display else 1
        ws_jobs.row_dimensions[row_idx].height = max(20, min(90, 16 * line_count + 4))

        for col_idx, val in enumerate(values, start=1):
            cell = ws_jobs.cell(row=row_idx, column=col_idx)
            cell.font = body_font
            cell.border = cell_border
            cell.alignment = Alignment(
                horizontal="center" if col_idx in (5, 6, 7, 10) else "left",
                vertical="center",
                wrap_text=col_idx in (2, 4, 9),
            )
            if is_zebra:
                cell.fill = zebra_fill

            # Status highlight
            if col_idx == 7 and status_color:
                cell.fill = PatternFill(start_color=status_color, end_color=status_color, fill_type="solid")
                cell.font = Font(name="Calibri", size=10, bold=True, color="0F172A")

            # Clickable hyperlink on Job Link column (column 8)
            if col_idx == 8 and isinstance(val, str) and _is_url(val):
                cell.hyperlink = val
                cell.value = val
                cell.font = link_font

    ws_jobs.freeze_panes = "A2"
    ws_jobs.auto_filter.ref = f"A1:{get_column_letter(len(JOBS_COLUMNS))}{max(1, len(rows) + 1)}"

    jobs_widths = {
        1: 30,  # Job Key
        2: 34,  # Role
        3: 24,  # Company
        4: 22,  # Location
        5: 16,  # Portal
        6: 14,  # Posted Date
        7: 14,  # Status
        8: 44,  # Job Link
        9: 46,  # Recruiters / Senior Employees
        10: 14,  # Added On
    }
    for col_idx, width in jobs_widths.items():
        ws_jobs.column_dimensions[get_column_letter(col_idx)].width = width

    # --- Sheet 2: Contacts ---
    ws_contacts = wb.create_sheet(title=CONTACTS_SHEET_NAME)
    ws_contacts.append(CONTACTS_COLUMNS)

    for col_idx in range(1, len(CONTACTS_COLUMNS) + 1):
        cell = ws_contacts.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = cell_border
    ws_contacts.row_dimensions[1].height = 26

    for row_idx, contact in enumerate(contact_rows, start=2):
        values = [
            contact.get("job_key", ""),
            contact.get("company", ""),
            contact.get("name", ""),
            contact.get("title", ""),
            contact.get("email", ""),
            contact.get("confidence", ""),
            contact.get("fetched_on", ""),
        ]
        ws_contacts.append(values)
        is_zebra = row_idx % 2 == 1
        ws_contacts.row_dimensions[row_idx].height = 20

        for col_idx, val in enumerate(values, start=1):
            cell = ws_contacts.cell(row=row_idx, column=col_idx)
            cell.font = body_font
            cell.border = cell_border
            cell.alignment = Alignment(
                horizontal="center" if col_idx in (6, 7) else "left",
                vertical="center",
                wrap_text=col_idx in (2, 4),
            )
            if is_zebra:
                cell.fill = zebra_fill
            if col_idx == 5 and isinstance(val, str):
                if "@" in val:
                    cell.hyperlink = f"mailto:{val}"
                    cell.font = link_font
                elif _is_url(val):
                    cell.hyperlink = val
                    cell.font = link_font

    ws_contacts.freeze_panes = "A2"
    ws_contacts.auto_filter.ref = (
        f"A1:{get_column_letter(len(CONTACTS_COLUMNS))}{max(1, len(contact_rows) + 1)}"
    )

    contact_widths = {
        1: 30,  # Job Key
        2: 24,  # Company
        3: 24,  # Name
        4: 32,  # Title
        5: 32,  # Email
        6: 13,  # Confidence
        7: 14,  # Fetched On
    }
    for col_idx, width in contact_widths.items():
        ws_contacts.column_dimensions[get_column_letter(col_idx)].width = width

    # Atomic save
    excel_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(excel_path.parent), prefix=".aiml_jobs.", suffix=".xlsx")
    os.close(fd)
    try:
        wb.save(tmp_name)
        os.replace(tmp_name, excel_path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
    return excel_path


def sync_google_sheets(
    csv_path: Path = TRACKER_CSV,
    store_path: Path = CONTACTS_STORE_PATH,
) -> dict[str, Any]:
    """Optionally mirror `Jobs` and `Contacts` tabs to Google Sheets via `gspread`."""
    creds_env = (os.getenv("GOOGLE_SHEETS_CREDS") or "").strip()
    sheet_id = (os.getenv("GOOGLE_SHEET_ID") or "").strip()
    if not creds_env or not sheet_id:
        return {"synced": False, "reason": "GOOGLE_SHEETS_CREDS or GOOGLE_SHEET_ID not configured"}

    try:
        import gspread  # type: ignore
    except ImportError:
        return {"synced": False, "reason": "gspread is not installed"}

    try:
        if creds_env.startswith("{"):
            client = gspread.service_account_from_dict(json.loads(creds_env))
        else:
            client = gspread.service_account(filename=creds_env)
        spreadsheet = client.open_by_key(sheet_id)

        jobs = list_jobs(csv_path=csv_path, store_path=store_path)
        store = load_contacts_store(store_path)
        contact_rows = store.get("rows", [])

        def _get_or_create_ws(title: str, cols: int):
            try:
                return spreadsheet.worksheet(title)
            except gspread.WorksheetNotFound:
                return spreadsheet.add_worksheet(title=title, rows=max(100, len(jobs) + 20), cols=cols)

        ws_jobs = _get_or_create_ws(JOBS_SHEET_NAME, len(JOBS_COLUMNS))
        jobs_payload = [JOBS_COLUMNS]
        for j in jobs:
            link_cell = (
                f'=HYPERLINK("{j["job_link"]}", "{j["job_link"]}")'
                if _is_url(j["job_link"])
                else j["job_link"]
            )
            jobs_payload.append(
                [
                    j["job_key"],
                    j["role"],
                    j["company"],
                    j["location"],
                    j["portal"],
                    j["posted_date"],
                    j["status"],
                    link_cell,
                    j["recruiters_contacts"],
                    j["added_on"],
                ]
            )
        ws_jobs.clear()
        ws_jobs.update(jobs_payload, value_input_option="USER_ENTERED")

        ws_contacts = _get_or_create_ws(CONTACTS_SHEET_NAME, len(CONTACTS_COLUMNS))
        contacts_payload = [CONTACTS_COLUMNS]
        for c in contact_rows:
            contacts_payload.append(
                [
                    c.get("job_key", ""),
                    c.get("company", ""),
                    c.get("name", ""),
                    c.get("title", ""),
                    c.get("email", ""),
                    c.get("confidence", ""),
                    c.get("fetched_on", ""),
                ]
            )
        ws_contacts.clear()
        ws_contacts.update(contacts_payload, value_input_option="USER_ENTERED")
        return {"synced": True, "jobs_count": len(jobs), "contacts_count": len(contact_rows)}
    except Exception as exc:  # pragma: no cover - external network/auth failure
        return {"synced": False, "reason": str(exc)}


def sync_all(
    csv_path: Path = TRACKER_CSV,
    excel_path: Path = EXCEL_PATH,
    store_path: Path = CONTACTS_STORE_PATH,
    *,
    sync_sheets: bool = True,
) -> dict[str, Any]:
    """Normalize CSV, regenerate Excel workbook, and optionally mirror to Google Sheets."""
    rows = load_jobs_csv(csv_path)
    save_jobs_csv(rows, csv_path)
    out_excel = sync_excel(csv_path=csv_path, excel_path=excel_path, store_path=store_path)
    gs_result = (
        sync_google_sheets(csv_path=csv_path, store_path=store_path)
        if sync_sheets
        else {"synced": False, "reason": "skipped"}
    )
    return {
        "jobs_count": len(rows),
        "csv_path": str(csv_path),
        "excel_path": str(out_excel),
        "google_sheets": gs_result,
    }


def upsert_jobs(
    new_jobs: list[dict[str, Any]],
    csv_path: Path = TRACKER_CSV,
    excel_path: Path = EXCEL_PATH,
    store_path: Path = CONTACTS_STORE_PATH,
    *,
    sync_sheets: bool = True,
) -> dict[str, Any]:
    """Append deduplicated new jobs to CSV and sync Excel (+ optional Google Sheets).

    Always leaves `recruiters_contacts` empty for newly scraped jobs.
    """
    existing = load_jobs_csv(csv_path)
    existing_keys = {r["job_key"] for r in existing if r.get("job_key")}
    existing_pairs = {(norm(r["company"]), norm(r["role"])) for r in existing if r.get("company")}
    existing_urls = {r["source"].rstrip("/") for r in existing if _is_url(r.get("source", ""))}

    today = date.today().isoformat()
    added_keys: list[str] = []

    for job in new_jobs:
        company = (job.get("company") or "").strip()
        role = (job.get("role") or job.get("title") or "").strip()
        url = (job.get("job_link") or job.get("url") or job.get("source") or "").strip()
        if not company or not role:
            continue
        jk = (job.get("job_key") or "").strip() or make_key(company, role, url)
        pair = (norm(company), norm(role))
        norm_url = url.rstrip("/") if _is_url(url) else ""

        if jk in existing_keys or pair in existing_pairs or (norm_url and norm_url in existing_urls):
            continue

        row = _normalize_csv_row(
            {
                "job_key": jk,
                "date": (job.get("added_on") or today).strip(),
                "company": company,
                "sector": (job.get("sector") or "AI / ML").strip(),
                "role": role,
                "role_type": (job.get("role_type") or "").strip(),
                "location": (job.get("location") or "").strip(),
                "channel": (job.get("portal") or job.get("channel") or "").strip(),
                "posted_date": (job.get("posted_date") or today).strip(),
                "status": (job.get("status") or "new").strip(),
                "contact_person": "",
                # Strictly empty by default — never auto-fetch emails during scraping
                "recruiters_contacts": "",
                "fit_rating": (job.get("fit_rating") or "").strip(),
                "notes": (job.get("notes") or "").strip(),
                "cv_file": "",
                "cover_letter_file": "",
                "source": url,
                "deadline": (job.get("deadline") or "").strip(),
            }
        )
        existing.append(row)
        existing_keys.add(jk)
        existing_pairs.add(pair)
        if norm_url:
            existing_urls.add(norm_url)
        added_keys.append(jk)

    save_jobs_csv(existing, csv_path)
    out_excel = sync_excel(csv_path=csv_path, excel_path=excel_path, store_path=store_path)
    gs_result = (
        sync_google_sheets(csv_path=csv_path, store_path=store_path)
        if sync_sheets
        else {"synced": False, "reason": "skipped"}
    )
    return {
        "added_count": len(added_keys),
        "added_keys": added_keys,
        "total_jobs": len(existing),
        "excel_path": str(out_excel),
        "google_sheets": gs_result,
    }


def update_job_status(
    job_key: str,
    status: str,
    csv_path: Path = TRACKER_CSV,
    excel_path: Path = EXCEL_PATH,
    store_path: Path = CONTACTS_STORE_PATH,
    *,
    sync_sheets: bool = True,
) -> dict[str, Any] | None:
    """Update a job's `Status` in CSV + Excel (+ optional Google Sheets)."""
    rows = load_jobs_csv(csv_path)
    updated_row: dict[str, str] | None = None
    for row in rows:
        if row["job_key"] == job_key:
            row["status"] = status.strip()
            updated_row = row
            break
    if updated_row is None:
        return None

    save_jobs_csv(rows, csv_path)
    sync_excel(csv_path=csv_path, excel_path=excel_path, store_path=store_path)
    if sync_sheets:
        sync_google_sheets(csv_path=csv_path, store_path=store_path)

    store = load_contacts_store(store_path)
    contacts_map = _contacts_by_job_map(store)
    return _row_to_job_view(updated_row, contacts=contacts_map.get(job_key, []))


def save_job_contacts(
    job_key: str,
    company: str,
    contacts: list[dict[str, Any]],
    *,
    domain: str = "",
    fetched_on: str | None = None,
    csv_path: Path = TRACKER_CSV,
    excel_path: Path = EXCEL_PATH,
    store_path: Path = CONTACTS_STORE_PATH,
    sync_sheets: bool = True,
) -> dict[str, Any] | None:
    """Write fetched contacts to the job row (`Recruiters / Senior Employees`),
    append to the `Contacts` tab, update domain cache, and sync CSV + Excel."""
    rows = load_jobs_csv(csv_path)
    target_row: dict[str, str] | None = None
    for row in rows:
        if row["job_key"] == job_key:
            target_row = row
            break
    if target_row is None:
        return None

    fetched_date = fetched_on or date.today().isoformat()
    formatted = format_contacts_cell(contacts, sep="; ")
    target_row["recruiters_contacts"] = formatted

    store = load_contacts_store(store_path)
    if domain:
        clean_domain = domain.strip().lower()
        store["by_domain"][clean_domain] = {
            "domain": clean_domain,
            "company": company,
            "fetched_on": fetched_date,
            "contacts": [
                {
                    "name": (c.get("name") or "").strip(),
                    "title": (c.get("title") or "").strip(),
                    "email": (c.get("email") or "").strip(),
                    "linkedin_url": (c.get("linkedin_url") or "").strip(),
                    "source": (c.get("source") or "").strip(),
                    "confidence": c.get("confidence", ""),
                }
                for c in contacts
            ],
        }

    # Append deduplicated contact rows for the `Contacts` sheet
    existing_pairs = {
        (r.get("job_key"), (r.get("email") or r.get("linkedin_url") or "").strip().lower())
        for r in store.get("rows", [])
    }
    job_contact_rows: list[dict[str, Any]] = []
    for c in contacts:
        email_or_url = (c.get("email") or c.get("linkedin_url") or "").strip()
        row_obj = {
            "job_key": job_key,
            "company": company,
            "name": (c.get("name") or "").strip(),
            "title": (c.get("title") or "").strip(),
            "email": email_or_url,
            "linkedin_url": (c.get("linkedin_url") or "").strip(),
            "source": (c.get("source") or "").strip(),
            "confidence": c.get("confidence", ""),
            "fetched_on": fetched_date,
        }
        job_contact_rows.append(row_obj)
        pair = (job_key, email_or_url.lower())
        if pair not in existing_pairs:
            store["rows"].append(row_obj)
            existing_pairs.add(pair)

    save_contacts_store(store, store_path)
    save_jobs_csv(rows, csv_path)
    sync_excel(csv_path=csv_path, excel_path=excel_path, store_path=store_path)
    if sync_sheets:
        sync_google_sheets(csv_path=csv_path, store_path=store_path)

    return _row_to_job_view(target_row, contacts=job_contact_rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync job_search_tracker.csv to Excel and Google Sheets.")
    parser.add_argument("command", nargs="?", default="sync", choices=("sync", "list"))
    parser.add_argument("--no-gsheets", action="store_true", help="Skip optional Google Sheets mirroring.")
    args = parser.parse_args()

    if args.command == "list":
        print(json.dumps(list_jobs(), indent=2, ensure_ascii=False))
        return 0

    summary = sync_all(sync_sheets=not args.no_gsheets)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
