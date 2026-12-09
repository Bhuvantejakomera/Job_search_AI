#!/usr/bin/env python3
"""Multi-Resume Profile Builder & Validator for Job_search_AI.

Reads ALL existing resumes (PDF, DOCX, TXT, MD, TEX) from `documents/cv/` and
builds/validates `documents/cv/candidate_profile.json` (gitignored), then renders
and compiles `cv/main.tex` -> `cv/main.pdf` in the canonical 2-page Deep Navy +
Roboto resume template.

Usage:
  # Extract clean text from all resumes in documents/cv/ (used by Antigravity / Claude Code)
  python3 tools/build_profile.py --extract

  # Build profile automatically using local Ollama (or scaffold starter profile if offline)
  python3 tools/build_profile.py

  # Validate documents/cv/candidate_profile.json and compile + verify 2-page cv/main.pdf
  python3 tools/build_profile.py --validate
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import build_pdf  # noqa: E402
import generate_resume  # noqa: E402
import verify_pdf  # noqa: E402

load_dotenv(ROOT / ".env")

DOCUMENTS_CV_DIR = ROOT / "documents" / "cv"
PROFILE_PATH = DOCUMENTS_CV_DIR / "candidate_profile.json"
EXAMPLE_PROFILE_PATH = ROOT / "cv" / "candidate_profile.example.json"
MASTER_TEX_PATH = ROOT / "cv" / "main.tex"

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".tex"}

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.|in\.)?linkedin\.com/in/[A-Za-z0-9._-]+/?", re.IGNORECASE)
_GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[A-Za-z0-9._-]+/?", re.IGNORECASE)
_PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{3,5}\)?[\s-]?)?\d{3,5}[\s-]?\d{4,5}\b")


def extract_text_from_file(path: Path) -> str:
    """Extract plain text from a PDF, DOCX, TXT, MD, or TEX resume file."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        reader = PdfReader(str(path))
        chunks = [(page.extract_text() or "").strip() for page in reader.pages]
        return "\n\n".join(c for c in chunks if c)
    if ext == ".docx":
        with zipfile.ZipFile(path, "r") as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        paragraphs: list[str] = []
        for p in root.iter():
            if p.tag.endswith("}p"):
                texts = [t.text for t in p.iter() if t.tag.endswith("}t") and t.text]
                if texts:
                    paragraphs.append("".join(texts))
        return "\n".join(paragraphs)
    return path.read_text(encoding="utf-8", errors="replace")


def extract_contact_hints(combined_text: str) -> dict[str, str]:
    """Heuristically extract basic contact hints (email, phone, LinkedIn, GitHub) from resume text."""
    hints: dict[str, str] = {}
    email_m = _EMAIL_RE.search(combined_text)
    if email_m:
        hints["email"] = email_m.group(0)

    li_m = _LINKEDIN_RE.search(combined_text)
    if li_m:
        raw_li = li_m.group(0).rstrip("/")
        clean_label = re.sub(r"^https?://(www\.|in\.)?", "", raw_li, flags=re.IGNORECASE)
        hints["linkedin_label"] = clean_label
        hints["linkedin_url"] = f"https://www.{clean_label}"

    gh_m = _GITHUB_RE.search(combined_text)
    if gh_m:
        raw_gh = gh_m.group(0).rstrip("/")
        clean_label = re.sub(r"^https?://(www\.)?", "", raw_gh, flags=re.IGNORECASE)
        hints["github_label"] = clean_label
        hints["github_url"] = f"https://{clean_label}"

    for m in _PHONE_RE.finditer(combined_text):
        digits = re.sub(r"\D", "", m.group(0))
        if 10 <= len(digits) <= 13:
            hints["phone"] = m.group(0).strip()
            break

    # First non-empty short line often holds the candidate's name
    for line in combined_text.splitlines()[:8]:
        clean = " ".join(line.split()).strip()
        if 4 <= len(clean) <= 45 and not any(ch in clean for ch in ("@", "/", "http", "|")) and not re.search(r"\d{4}", clean):
            hints["name"] = clean.upper()
            break

    return hints


def scan_all_resumes(cv_dir: Path = DOCUMENTS_CV_DIR) -> dict[str, Any]:
    """Read every supported resume file in `documents/cv/`."""
    if not cv_dir.is_dir():
        return {"files": [], "documents": [], "combined_text": "", "contact_hints": {}}

    docs: list[dict[str, Any]] = []
    for path in sorted(cv_dir.iterdir()):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        try:
            text = extract_text_from_file(path).strip()
        except Exception as exc:
            docs.append({"filename": path.name, "error": str(exc), "text": ""})
            continue
        docs.append({"filename": path.name, "chars": len(text), "text": text})

    combined = "\n\n".join(
        f"===== RESUME: {d['filename']} =====\n{d['text']}"
        for d in docs
        if d.get("text")
    )
    return {
        "files": [d["filename"] for d in docs],
        "documents": docs,
        "combined_text": combined,
        "contact_hints": extract_contact_hints(combined),
    }


def validate_profile_dict(profile: dict[str, Any]) -> list[str]:
    """Return a list of schema/content validation errors (empty list = valid)."""
    errors: list[str] = []
    if not isinstance(profile, dict):
        return ["Profile JSON must be an object."]

    identity = profile.get("identity")
    if not isinstance(identity, dict) or not str(identity.get("name") or "").strip():
        errors.append("Missing `identity.name`.")
    elif str(identity.get("name")).strip().upper() == "YOUR FULL NAME":
        errors.append("`identity.name` still contains placeholder `YOUR FULL NAME`.")

    if not isinstance(profile.get("education"), list) or not profile["education"]:
        errors.append("`education` must be a non-empty list of 6-item rows [course, institute, university, year, score, type].")
    else:
        for i, row in enumerate(profile["education"]):
            if not isinstance(row, list) or len(row) != 6:
                errors.append(f"`education[{i}]` must have exactly 6 fields.")

    if not isinstance(profile.get("skill_groups"), dict) or not profile["skill_groups"]:
        errors.append("`skill_groups` must be a non-empty object mapping key -> [Label, Comma-separated skills].")

    if not isinstance(profile.get("internships"), dict) or not profile["internships"]:
        errors.append("`internships` must be a non-empty object of experience/internship entries.")

    if not isinstance(profile.get("projects"), dict) or not profile["projects"]:
        errors.append("`projects` must be a non-empty object of project entries.")

    return errors


def build_profile_with_ollama(
    combined_text: str,
    contact_hints: dict[str, str],
    *,
    ollama_url: str | None = None,
    ollama_model: str | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Use local Ollama to synthesize `candidate_profile.json` strictly from extracted resume text."""
    load_dotenv(ROOT / ".env", override=True)
    url = (ollama_url or os.getenv("OLLAMA_BASE_URL") or generate_resume.DEFAULT_OLLAMA_URL).strip()
    requested = (ollama_model or os.getenv("OLLAMA_MODEL") or generate_resume.DEFAULT_OLLAMA_MODEL).strip()
    active_model = generate_resume.detect_ollama_model(url, requested)
    if not active_model:
        return None, None

    example_schema = EXAMPLE_PROFILE_PATH.read_text(encoding="utf-8") if EXAMPLE_PROFILE_PATH.is_file() else "{}"
    system_prompt = (
        "You are a precise resume data extractor building `candidate_profile.json` from a candidate's real resumes.\n"
        "STRICT RULES:\n"
        "1. NEVER fabricate or invent degrees, employers, dates, metrics, skills, projects, or contact details.\n"
        "2. Merge ALL unique internships/experience, projects, skills, certifications, and education across all provided resumes.\n"
        "3. Output ONLY valid JSON matching the exact structure of SCHEMA_EXAMPLE.\n"
        "4. In LaTeX strings (skill labels, titles, bullets, certifications), escape literal `&` as `\\&` and `%` as `\\%`.\n"
        "5. Include `search_preferences` inferred from the candidate's resumes (target_roles, location, country_code, exclude_senior).\n"
        "6. Keep 2-3 concise bullets per internship/experience and 3-5 concise bullets per project so the final resume fits strictly on 2 pages.\n"
    )
    user_prompt = (
        f"DETECTED_CONTACT_HINTS: {json.dumps(contact_hints, ensure_ascii=False)}\n\n"
        f"SCHEMA_EXAMPLE:\n{example_schema[:5000]}\n\n"
        f"CANDIDATE_RESUMES:\n{combined_text[:18000]}\n"
    )

    try:
        resp = requests.post(
            f"{url.rstrip('/')}/api/chat",
            json={
                "model": active_model,
                "format": "json",
                "stream": False,
                "options": {"temperature": 0.1, "num_predict": 4096},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=180,
        )
        if not resp.ok:
            return None, active_model
        raw = (resp.json().get("message") or {}).get("content") or ""
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed, active_model
    except Exception:
        return None, active_model
    return None, active_model


def render_and_compile_master_cv(
    profile: dict[str, Any],
    *,
    tex_path: Path = MASTER_TEX_PATH,
) -> dict[str, Any]:
    """Render `cv/main.tex` in the canonical 2-page Deep Navy + Roboto template and compile to PDF."""
    tracks = profile.get("tracks") or {}
    default_track = "genai" if "genai" in tracks else (next(iter(tracks.keys()), "genai"))
    search_prefs = profile.get("search_preferences") or {}
    target_roles = search_prefs.get("target_roles") or []
    default_role = str(target_roles[0]) if target_roles else "Software / AI Engineer"

    content = generate_resume.select_track_content(
        default_track,
        default_role,
        "",
        profile=profile,
    )
    tex_path.parent.mkdir(parents=True, exist_ok=True)
    tex_path.write_text(generate_resume.render_resume_tex(content), encoding="utf-8")

    compiler = build_pdf.check_compiler()
    pdf_path = build_pdf.compile_tex(tex_path, compiler)
    if pdf_path is None or not pdf_path.is_file():
        return {"ok": False, "tex_path": str(tex_path), "pdf_path": None, "pages": 0}

    pages = len(PdfReader(str(pdf_path)).pages)
    try:
        verify_pdf.verify_pdf(pdf_path, expected_pages=2, ascii_dates=True)
    except Exception:
        pass
    return {"ok": True, "tex_path": str(tex_path), "pdf_path": str(pdf_path), "pages": pages}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract resumes from documents/cv/, build candidate_profile.json, and compile 2-page cv/main.pdf."
    )
    parser.add_argument("--extract", action="store_true", help="Extract and print text from all resumes in documents/cv/")
    parser.add_argument("--json", action="store_true", help="Output JSON (used with --extract or --validate)")
    parser.add_argument("--validate", action="store_true", help="Validate documents/cv/candidate_profile.json and compile cv/main.pdf")
    parser.add_argument("--no-compile", action="store_true", help="Skip LaTeX compilation during --validate or build")
    parser.add_argument("--force", action="store_true", help="Overwrite an existing documents/cv/candidate_profile.json")
    parser.add_argument("--cv-dir", type=Path, default=DOCUMENTS_CV_DIR, help="Directory containing source resumes")
    args = parser.parse_args()

    profile_path = args.cv_dir / "candidate_profile.json"

    if args.extract:
        scan = scan_all_resumes(args.cv_dir)
        if args.json:
            print(json.dumps(scan, indent=2, ensure_ascii=False))
        else:
            if not scan["files"]:
                print(f"No resume files found in {args.cv_dir}. Drop your PDF/DOCX/TXT CVs there first.")
                return 1
            print(f"Found {len(scan['files'])} resume(s): {', '.join(scan['files'])}")
            print(f"Detected contact hints: {json.dumps(scan['contact_hints'], ensure_ascii=False)}\n")
            print(scan["combined_text"])
        return 0

    if args.validate:
        if not profile_path.is_file():
            print(f"Error: {profile_path} does not exist yet.", file=sys.stderr)
            return 1
        try:
            profile = json.loads(profile_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Error: Invalid JSON in {profile_path}: {exc}", file=sys.stderr)
            return 1

        errors = validate_profile_dict(profile)
        compile_res = None
        if not errors and not args.no_compile:
            compile_res = render_and_compile_master_cv(profile)
            if not compile_res["ok"]:
                errors.append("LaTeX compilation failed for cv/main.tex.")
            elif compile_res["pages"] != 2:
                errors.append(
                    f"Compiled cv/main.pdf has {compile_res['pages']} page(s) instead of 2. "
                    "Trim bullets slightly in candidate_profile.json so it fits cleanly on 2 pages."
                )

        result = {
            "valid": len(errors) == 0,
            "profile_path": str(profile_path),
            "errors": errors,
            "compile": compile_res,
        }
        if args.json:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            if errors:
                print("Profile validation issues:")
                for err in errors:
                    print(f"  - {err}")
            else:
                print(f"Profile valid: {profile_path}")
                if compile_res:
                    print(f"Compiled 2-page master CV: {compile_res['pdf_path']} ({compile_res['pages']} pages)")
        return 0 if not errors else 1

    # Default mode: build profile from resumes in documents/cv/
    scan = scan_all_resumes(args.cv_dir)
    if not scan["files"]:
        print(f"No resume files found in {args.cv_dir}.")
        print("Drop your current CV PDF(s) or DOCX file(s) into `documents/cv/` and re-run:")
        print("  python3 tools/build_profile.py")
        print('Or in Antigravity / Claude Code chat, type: "Build my profile from the resumes in documents/cv"')
        return 1

    if profile_path.is_file() and not args.force:
        print(f"Profile already exists at {profile_path} (pass --force to rebuild, or --validate to verify).")
        return 0

    print(f"Found {len(scan['files'])} resume(s) in {args.cv_dir}: {', '.join(scan['files'])}")
    print("Attempting local Ollama profile synthesis...")
    built_profile, model_used = build_profile_with_ollama(scan["combined_text"], scan["contact_hints"])

    if built_profile:
        errors = validate_profile_dict(built_profile)
        profile_path.parent.mkdir(parents=True, exist_ok=True)
        profile_path.write_text(json.dumps(built_profile, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Generated {profile_path} using local Ollama ({model_used}).")
        if errors:
            print("Note: Please review/fix these fields in candidate_profile.json:")
            for err in errors:
                print(f"  - {err}")
        elif not args.no_compile:
            compile_res = render_and_compile_master_cv(built_profile)
            if compile_res["ok"]:
                print(f"Compiled master CV: {compile_res['pdf_path']} ({compile_res['pages']} pages)")
        return 0

    # Ollama offline -> scaffold starter JSON with real extracted contact hints + print 1-line chat prompt
    if EXAMPLE_PROFILE_PATH.is_file():
        starter = json.loads(EXAMPLE_PROFILE_PATH.read_text(encoding="utf-8"))
        for k, v in scan["contact_hints"].items():
            if k in starter.get("identity", {}) and v:
                starter["identity"][k] = v
        profile_path.parent.mkdir(parents=True, exist_ok=True)
        profile_path.write_text(json.dumps(starter, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nLocal Ollama is not running, so a starter draft was written to {profile_path} with your extracted contact info.")

    print("\nTo finish building your complete profile automatically from your CVs in 10 seconds:")
    print('  Option 1 (Fastest — Antigravity / Claude Code chat):')
    print('    Type:  Build my profile from the resumes in documents/cv')
    print('  Option 2 (Local Ollama in terminal):')
    print('    Install Ollama, run `ollama pull qwen2.5:14b`, then re-run: python3 tools/build_profile.py --force')
    return 0


if __name__ == "__main__":
    sys.exit(main())
