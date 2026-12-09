#!/usr/bin/env python3
"""Credit-wise SerpAPI usage tracker & cooldown guard.

Tracks monthly SerpAPI calls in `exports/serpapi_usage.json` (gitignored) so the
free 100 searches/month quota is never accidentally burned by repeat sync clicks.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
USAGE_PATH = ROOT / "exports" / "serpapi_usage.json"

DEFAULT_MONTHLY_BUDGET = 95  # Keeps a 5-credit safety buffer under SerpAPI's 100/mo free tier
DEFAULT_JOB_COOLDOWN_HOURS = 6


def _current_month(now: datetime | None = None) -> str:
    dt = now or datetime.now(timezone.utc)
    return dt.strftime("%Y-%m")


def get_budget_config() -> tuple[int, int]:
    """Return `(monthly_budget, job_cooldown_hours)` from `.env` or safe defaults."""
    load_dotenv(ROOT / ".env", override=True)
    try:
        budget = int(os.getenv("SERPAPI_MONTHLY_BUDGET") or DEFAULT_MONTHLY_BUDGET)
    except ValueError:
        budget = DEFAULT_MONTHLY_BUDGET
    try:
        cooldown = int(os.getenv("SERPAPI_JOB_COOLDOWN_HOURS") or DEFAULT_JOB_COOLDOWN_HOURS)
    except ValueError:
        cooldown = DEFAULT_JOB_COOLDOWN_HOURS
    return max(1, budget), max(0, cooldown)


def load_usage(usage_path: Path = USAGE_PATH) -> dict[str, Any]:
    if not usage_path.is_file():
        return {"months": {}, "last_job_sync": None}
    try:
        data = json.loads(usage_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"months": {}, "last_job_sync": None}
        data.setdefault("months", {})
        data.setdefault("last_job_sync", None)
        return data
    except (OSError, json.JSONDecodeError):
        return {"months": {}, "last_job_sync": None}


def save_usage(data: dict[str, Any], usage_path: Path = USAGE_PATH) -> None:
    usage_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(usage_path.parent), prefix=".serpapi.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp_name, usage_path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def get_usage_summary(
    usage_path: Path = USAGE_PATH,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return current month SerpAPI usage, remaining budget, and cooldown state."""
    load_dotenv(ROOT / ".env", override=True)
    configured = bool((os.getenv("SERPAPI_KEY") or "").strip())
    budget, cooldown_hours = get_budget_config()
    dt = now or datetime.now(timezone.utc)
    month = _current_month(dt)
    data = load_usage(usage_path)
    m_entry = data.get("months", {}).get(month, {"used": 0, "job_syncs": 0, "contact_lookups": 0})
    used = int(m_entry.get("used", 0))
    remaining = max(0, budget - used)

    last_sync_raw = data.get("last_job_sync")
    cooldown_active = False
    minutes_until_next_sync = 0
    if last_sync_raw and cooldown_hours > 0:
        try:
            last_dt = datetime.fromisoformat(str(last_sync_raw).replace("Z", "+00:00"))
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            next_allowed = last_dt + timedelta(hours=cooldown_hours)
            if dt < next_allowed:
                cooldown_active = True
                minutes_until_next_sync = max(1, int((next_allowed - dt).total_seconds() // 60))
        except ValueError:
            pass

    return {
        "configured": configured,
        "month": month,
        "used": used,
        "budget": budget,
        "remaining": remaining,
        "job_syncs": int(m_entry.get("job_syncs", 0)),
        "contact_lookups": int(m_entry.get("contact_lookups", 0)),
        "last_job_sync": last_sync_raw,
        "cooldown_hours": cooldown_hours,
        "cooldown_active": cooldown_active,
        "minutes_until_next_sync": minutes_until_next_sync,
    }


def can_spend_credit(
    kind: str,
    *,
    usage_path: Path = USAGE_PATH,
    force: bool = False,
    now: datetime | None = None,
    has_api_key: bool | None = None,
) -> tuple[bool, str]:
    """Check whether spending 1 SerpAPI credit (`job_sync` or `contact_lookup`) is allowed."""
    summary = get_usage_summary(usage_path, now=now)
    configured = summary["configured"] if has_api_key is None else bool(has_api_key)
    if not configured:
        return False, "SERPAPI_KEY is not configured in .env."
    if summary["remaining"] <= 0:
        return (
            False,
            f"SerpAPI monthly safety budget reached ({summary['used']}/{summary['budget']} used in {summary['month']}).",
        )
    if kind == "job_sync" and summary["cooldown_active"] and not force:
        mins = summary["minutes_until_next_sync"]
        hrs = mins // 60
        rem_m = mins % 60
        wait_str = f"{hrs}h {rem_m}m" if hrs else f"{rem_m}m"
        return (
            False,
            f"SerpAPI job sync cooldown active ({summary['cooldown_hours']}h guard — next run in {wait_str}) to conserve credits.",
        )
    return True, "ok"


def record_credit_spent(
    kind: str,
    *,
    usage_path: Path = USAGE_PATH,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Record 1 SerpAPI credit spent (`job_sync` or `contact_lookup`)."""
    dt = now or datetime.now(timezone.utc)
    month = _current_month(dt)
    data = load_usage(usage_path)
    m_entry = data["months"].setdefault(month, {"used": 0, "job_syncs": 0, "contact_lookups": 0})
    m_entry["used"] = int(m_entry.get("used", 0)) + 1
    if kind == "job_sync":
        m_entry["job_syncs"] = int(m_entry.get("job_syncs", 0)) + 1
        data["last_job_sync"] = dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    elif kind == "contact_lookup":
        m_entry["contact_lookups"] = int(m_entry.get("contact_lookups", 0)) + 1
    save_usage(data, usage_path)
    return get_usage_summary(usage_path, now=dt)
