#!/usr/bin/env python3
"""FastAPI backend for Job_search_AI.

Run locally:
  uvicorn api.main:app --reload --port 8000
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv
from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

load_dotenv(ROOT / ".env")

import auto_scrape_2days  # noqa: E402
import find_contacts  # noqa: E402
import generate_resume  # noqa: E402
import serpapi_budget  # noqa: E402
import sheet_manager  # noqa: E402

app = FastAPI(
    title="Job Search AI API",
    version="1.0.0",
    description="Backend API for 48-hour AI/ML job discovery, tracker sync, Excel export, and on-demand contact fetching.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class JobStatusUpdate(BaseModel):
    status: str = Field(..., min_length=1, max_length=64, description="New tracker status (e.g. new, drafted, applied, interview, offer, rejected, skipped)")


class FetchContactsRequest(BaseModel):
    domain: Optional[str] = Field(default=None, description="Optional company domain override (e.g. acme.com)")
    force_refresh: bool = Field(default=False, description="Bypass domain cache and query Hunter.io again")


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/usage")
async def get_usage() -> dict[str, Any]:
    return {"serpapi": serpapi_budget.get_usage_summary()}


@app.get("/api/jobs")
async def get_jobs(
    search: Optional[str] = Query(default=None, description="Filter across role, company, location, portal, and contacts"),
    status: Optional[str] = Query(default=None, description="Filter by exact status (case-insensitive)"),
    portal: Optional[str] = Query(default=None, description="Filter by portal name (case-insensitive substring)"),
    sort: str = Query(default="newest", description="Sort order: newest (default), relevant, or oldest"),
    bucket: Optional[str] = Query(default=None, description="Separate list filter: feed (un-applied) or applications (applied/interview/offer)"),
    include_expired: bool = Query(default=False, description="Include jobs expired after 5 days in the portal"),
) -> dict[str, Any]:
    sheet_manager.prune_expired_jobs(sync_sheets=False)
    all_jobs = sheet_manager.list_jobs(include_expired=include_expired)
    filtered = sheet_manager.list_jobs(
        search=search,
        status=status,
        portal=portal,
        sort=sort,
        bucket=bucket,
        include_expired=include_expired,
    )
    applications_count = sum(
        1 for j in all_jobs if (j.get("status") or "").strip().lower() in ("applied", "interview", "interviewing", "offer")
    )
    feed_count = len(all_jobs) - applications_count
    contacts_fetched_jobs = sum(
        1 for j in all_jobs if (j.get("contacts") or (j.get("recruiters_contacts") or "").strip())
    )
    contacts_fetched_total = sum(
        len(j.get("contacts") or [])
        if j.get("contacts")
        else len([c for c in (j.get("recruiters_contacts") or "").split(";") if c.strip()])
        for j in all_jobs
    )
    return {
        "total": len(all_jobs),
        "feed_count": feed_count,
        "applications_count": applications_count,
        "filtered": len(filtered),
        "contacts_fetched_jobs": contacts_fetched_jobs,
        "contacts_fetched_total": contacts_fetched_total,
        "serpapi_usage": serpapi_budget.get_usage_summary(),
        "jobs": filtered,
    }


@app.post("/api/jobs/sync")
async def sync_jobs(
    jobage: int = Query(default=2, ge=1, le=30, description="Freshness window in days (default: 2 = 48 hours)"),
    limit: int = Query(default=15, ge=1, le=50, description="Max results per portal query"),
) -> dict[str, Any]:
    try:
        result = await run_in_threadpool(
            auto_scrape_2days.run_scrape,
            jobage=jobage,
            limit_per_query=limit,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Job sync failed: {exc}") from exc
    return result


@app.patch("/api/jobs/{job_key}")
async def patch_job_status(job_key: str, payload: JobStatusUpdate) -> dict[str, Any]:
    updated = await run_in_threadpool(
        sheet_manager.update_job_status,
        job_key,
        payload.status,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_key}' not found")
    return {"job": updated}


@app.post("/api/jobs/{job_key}/fetch-contacts")
async def fetch_job_contacts(
    job_key: str,
    payload: Optional[FetchContactsRequest] = Body(default=None),
) -> dict[str, Any]:
    req = payload or FetchContactsRequest()
    try:
        result = await run_in_threadpool(
            find_contacts.fetch_contacts_for_job,
            job_key,
            domain=req.domain,
            force_refresh=req.force_refresh,
        )
    except find_contacts.ContactLookupError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return result


@app.get("/api/jobs/{job_key}/jd")
async def get_job_description(
    job_key: str,
    refresh: bool = Query(default=False, description="Force a fresh live JD fetch, bypassing exports/jd_cache.json"),
) -> dict[str, Any]:
    job = sheet_manager.get_job_by_key(job_key)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_key}' not found")
    jd = await run_in_threadpool(
        generate_resume.fetch_exact_jd,
        job,
        force_refresh=refresh,
    )
    description = jd.get("description") or ""
    skills = jd.get("skills") or []
    matched_keywords = generate_resume.extract_matched_jd_keywords(
        job["role"],
        description,
        skills,
    )
    return {
        "job_key": job_key,
        "company": job["company"],
        "role": job["role"],
        "location": job["location"],
        "portal": job["portal"],
        "job_link": job["job_link"],
        "source": jd.get("source", "none"),
        "cached": bool(jd.get("cached", False)),
        "description": description,
        "skills": skills,
        "matched_keywords": matched_keywords,
        "char_count": len(description),
    }


@app.post("/api/jobs/{job_key}/generate-resume")
async def generate_job_resume(job_key: str) -> dict[str, Any]:
    try:
        result = await run_in_threadpool(
            generate_resume.generate_resume_for_job,
            job_key,
        )
    except generate_resume.ResumeGenerationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return result


@app.get("/api/jobs/{job_key}/resume")
async def download_job_resume(job_key: str) -> FileResponse:
    rows = sheet_manager.load_jobs_csv()
    target_row = next((r for r in rows if r["job_key"] == job_key), None)
    if target_row is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_key}' not found")
    pdf_path = sheet_manager.resolve_resume_pdf_path(target_row)
    if pdf_path is None or not pdf_path.is_file():
        raise HTTPException(status_code=404, detail="Resume has not been generated for this job yet")
    safe_company = "".join(c if c.isalnum() else "_" for c in (target_row.get("company") or "Resume")).strip("_")
    safe_role = "".join(c if c.isalnum() else "_" for c in (target_row.get("role") or "")).strip("_")
    name_prefix = generate_resume.get_candidate_filename_prefix()
    filename = f"{name_prefix}_{safe_company}_{safe_role}.pdf".replace("__", "_")
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=filename,
    )


@app.get("/api/export/excel")
async def export_excel() -> FileResponse:
    excel_path = await run_in_threadpool(sheet_manager.sync_excel)
    if not excel_path.is_file():
        raise HTTPException(status_code=500, detail="Failed to generate Excel export")
    return FileResponse(
        path=str(excel_path),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename="aiml_fresher_jobs.xlsx",
    )
