---
framework_version: 1.0.0
---

# Agent Guidelines: AI Job Search

This workspace is structured to manage job search activities, scraper tools, CVs, cover letters, and interview preparation.

## Thin-Pointer Design (Single Source of Truth)

To prevent duplication and configuration drift across different AI agent frameworks (Claude Code, Google Antigravity, Codex, Cursor, Gemini CLI, etc.), this workspace uses a unified thin-pointer design. All agent runtimes should load the canonical specifications and candidate profiles from the files and directories below:

1. **Personal Candidate Profile:**
   - The candidate profile, contact details, education, and target preferences are defined in [CLAUDE.md](CLAUDE.md), [.claude/skills/job-application-assistant/](.claude/skills/job-application-assistant/) (specifically `01-candidate-profile.md`), and the local gitignored dashboard profile `documents/cv/candidate_profile.json` (templated from [cv/candidate_profile.example.json](cv/candidate_profile.example.json)).
2. **One-Prompt Profile Setup (Turnkey Onboarding):**
   - When a user asks to **"build my profile from the resumes in `documents/cv`"** (or runs `/setup` after placing their current CVs in `documents/cv/`):
     1. Run `python3 tools/build_profile.py --extract` to read all resume files (`.pdf`, `.docx`, `.txt`, `.md`, `.tex`) in `documents/cv/`.
     2. Synthesize 100% verified facts (zero fabrication) into **`documents/cv/candidate_profile.json`** (following [cv/candidate_profile.example.json](cv/candidate_profile.example.json) — keeping the exact canonical Deep Navy `#1B365D` + Roboto 2-page template, setting `experience_heading` and `search_preferences` to match the user's background and target roles/location), and also populate `CLAUDE.md` and `.claude/skills/job-application-assistant/01-candidate-profile.md`.
     3. Run `python3 tools/build_profile.py --validate` to validate the JSON schema, render `cv/main.tex` in the exact 2-page template, and compile + verify 2-page `cv/main.pdf`.
     4. Confirm setup is complete and give the two commands to start the dashboard (`uvicorn` + `bun run dev`).
3. **Canonical Workflow Specifications:**
   - The step-by-step instructions and triggers for tasks (setup, scrape, rank, apply, upskill, interview) are defined in the [.claude/](.claude/) directory (specifically under `.claude/skills/` and `.claude/commands/`).
   - Do not duplicate these rules or specifications. Treat `.claude/` files as the single source of truth.
4. **Portal Search Skills:**
   - Job-portal search CLIs live under [.agents/skills/](.agents/skills/) in the portable Agent Skills format (with a `SKILL.md` per portal). Codex and Antigravity discover these automatically; the `/scrape` workflow in [.claude/skills/job-scraper/](.claude/skills/job-scraper/) orchestrates them.
