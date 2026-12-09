#!/usr/bin/env python3
"""One-command workspace setup for Job_search_AI.

Prepares a fresh clone so anyone can start searching jobs, generating tailored
2-page PDF resumes, and fetching recruiter contacts in minutes:
  1. Installs Python dependencies (`requirements.txt`).
  2. Installs portal search CLI dependencies (`tools/install_portal_clis.py`).
  3. Installs Next.js dashboard dependencies (`web/`).
  4. Ensures a LaTeX compiler (`tectonic` or `xelatex`) is ready (downloads
     standalone `tectonic` into `tools/bin/tectonic` if needed).
  5. Creates `.env` from `.env.example` if missing (never overwrites existing `.env`).
  6. Checks `documents/cv/` and prints exact next steps to build your profile.

Usage:
  python3 tools/setup_workspace.py
  python3 tools/setup_workspace.py --build-profile
  python3 tools/setup_workspace.py --skip-tectonic
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS_BIN = ROOT / "tools" / "bin"
TECTONIC_LOCAL = TOOLS_BIN / "tectonic"
ENV_FILE = ROOT / ".env"
ENV_EXAMPLE = ROOT / ".env.example"
DOCUMENTS_CV_DIR = ROOT / "documents" / "cv"
CANDIDATE_PROFILE = DOCUMENTS_CV_DIR / "candidate_profile.json"


def _find_bun() -> str | None:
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
    return None


def _run(cmd: list[str], cwd: Path = ROOT, label: str = "") -> bool:
    if label:
        print(f"\n==> {label}")
    print(f"    $ {' '.join(cmd)}")
    proc = subprocess.run(cmd, cwd=str(cwd))
    if proc.returncode != 0:
        print(f"    [WARN] Command exited with code {proc.returncode}", file=sys.stderr)
        return False
    return True


def ensure_tectonic(*, skip: bool = False) -> bool:
    if TECTONIC_LOCAL.is_file() and os.access(TECTONIC_LOCAL, os.X_OK):
        print(f"\n==> LaTeX compiler ready: {TECTONIC_LOCAL}")
        return True
    for name in ("tectonic", "xelatex", "lualatex"):
        found = shutil.which(name)
        if found:
            print(f"\n==> LaTeX compiler ready: {found}")
            return True
    if skip:
        print("\n==> Skipping Tectonic installation (--skip-tectonic).")
        return False

    print("\n==> Installing standalone Tectonic compiler into tools/bin/tectonic ...")
    TOOLS_BIN.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="tectonic_install_") as tmp_dir:
        proc = subprocess.run(
            "curl --proto '=https' --tlsv1.2 -fsSL https://drop-sh.fullyjustified.net | sh",
            shell=True,
            cwd=tmp_dir,
        )
        downloaded = Path(tmp_dir) / "tectonic"
        if proc.returncode == 0 and downloaded.is_file():
            shutil.move(str(downloaded), str(TECTONIC_LOCAL))
            TECTONIC_LOCAL.chmod(0o755)
            print(f"    Installed standalone Tectonic at {TECTONIC_LOCAL}")
            return True

    print(
        "    [WARN] Could not auto-download Tectonic. Install manually via:\n"
        "           brew install tectonic   (macOS)\n"
        "           or https://tectonic-typesetting.github.io/",
        file=sys.stderr,
    )
    return False


def ensure_env_file() -> None:
    if ENV_FILE.is_file():
        print("\n==> .env already exists (kept untouched).")
        return
    if ENV_EXAMPLE.is_file():
        shutil.copy2(ENV_EXAMPLE, ENV_FILE)
        print("\n==> Created .env from .env.example (paste your optional SERPAPI_KEY / HUNTER_API_KEY inside .env).")
    else:
        print("\n==> [WARN] .env.example not found; create .env manually.")


def main() -> int:
    parser = argparse.ArgumentParser(description="One-command bootstrap for Job_search_AI.")
    parser.add_argument("--skip-pip", action="store_true", help="Skip installing Python requirements")
    parser.add_argument("--skip-web", action="store_true", help="Skip installing Next.js frontend dependencies")
    parser.add_argument("--skip-tectonic", action="store_true", help="Skip downloading standalone Tectonic")
    parser.add_argument(
        "--build-profile",
        action="store_true",
        help="Also run tools/build_profile.py from resumes in documents/cv/",
    )
    args = parser.parse_args()

    print("============================================================")
    print("  Job Search AI — One-Command Workspace Setup")
    print("============================================================")

    # 1. Python dependencies
    if not args.skip_pip:
        req = ROOT / "requirements.txt"
        if req.is_file():
            _run([sys.executable, "-m", "pip", "install", "-r", str(req)], label="Installing Python packages")

    # 2. Bun check + portal CLIs + Next.js frontend
    bun_bin = _find_bun()
    if not bun_bin:
        print(
            "\n[ERROR] Bun is not installed.\n"
            "Install Bun first: curl -fsSL https://bun.sh/install | bash\n"
            "Then re-run: python3 tools/setup_workspace.py",
            file=sys.stderr,
        )
        return 1

    _run([sys.executable, str(ROOT / "tools" / "install_portal_clis.py")], label="Installing portal search CLIs")

    if not args.skip_web and (ROOT / "web" / "package.json").is_file():
        _run([bun_bin, "install"], cwd=ROOT / "web", label="Installing Next.js dashboard dependencies")

    # 3. Standalone Tectonic LaTeX compiler
    ensure_tectonic(skip=args.skip_tectonic)

    # 4. Private .env file
    ensure_env_file()

    # 5. Documents & profile check
    DOCUMENTS_CV_DIR.mkdir(parents=True, exist_ok=True)
    resume_files = [
        p.name
        for p in sorted(DOCUMENTS_CV_DIR.iterdir())
        if p.is_file() and p.suffix.lower() in {".pdf", ".docx", ".txt", ".md", ".tex"}
    ]

    if args.build_profile:
        _run([sys.executable, str(ROOT / "tools" / "build_profile.py")], label="Building candidate profile from documents/cv/")

    print("\n============================================================")
    print("  Setup Complete!")
    print("============================================================")
    if CANDIDATE_PROFILE.is_file():
        print(f"  Profile ready: {CANDIDATE_PROFILE.relative_to(ROOT)}")
    elif resume_files:
        print(f"  Found {len(resume_files)} resume(s) in documents/cv/: {', '.join(resume_files)}")
        print("  Next step — build your profile in ONE step:")
        print('    - In Antigravity / Claude Code chat, type:  "Build my profile from the resumes in documents/cv"')
        print("    - OR in terminal (with Ollama running):     python3 tools/build_profile.py")
    else:
        print("  Next step — add your resume(s):")
        print("    1. Drop your current CV PDF(s) into:  documents/cv/")
        print('    2. In Antigravity / Claude Code chat, type:  "Build my profile from the resumes in documents/cv"')
        print("       (Or run: python3 tools/build_profile.py)")

    print("\n  To launch the dashboard (2 terminals):")
    print("    Terminal 1: python3 -m uvicorn api.main:app --reload --port 8000")
    print(f"    Terminal 2: cd web && {bun_bin} run dev")
    print("    Browser:    http://localhost:3000")
    return 0


if __name__ == "__main__":
    sys.exit(main())
