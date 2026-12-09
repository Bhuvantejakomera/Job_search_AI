# Job Search AI

<p align="center">
  <a href="https://github.com/Bhuvantejakomera/Job_search_AI/blob/master/LICENSE"><img src="https://img.shields.io/badge/license-MIT-2A9D8F?style=flat" alt="MIT license"></a>
  &nbsp;
  <a href="https://fastapi.tiangolo.com"><img src="https://img.shields.io/badge/Backend-FastAPI-009688?style=flat&logo=fastapi&logoColor=white" alt="FastAPI"></a>
  &nbsp;
  <a href="https://nextjs.org"><img src="https://img.shields.io/badge/Frontend-Next.js_15-000000?style=flat&logo=nextdotjs&logoColor=white" alt="Next.js"></a>
  &nbsp;
  <a href="https://bun.sh"><img src="https://img.shields.io/badge/Runtime-Bun-fbf0df?style=flat&logo=bun&logoColor=black" alt="Bun"></a>
  &nbsp;
  <a href="https://www.python.org"><img src="https://img.shields.io/badge/Python-3.9+-3776AB?style=flat&logo=python&logoColor=white" alt="Python"></a>
</p>

<p align="center">
  A full-stack, agentic job discovery, recruiter outreach, and tailored 2-page LaTeX resume platform.<br>
  Run it as a local <b>Next.js + FastAPI web dashboard</b>, from the <b>terminal</b>, or inside <b>Google Antigravity / Claude Code</b>.
</p>

<p align="center">
  <a href="#features"><b>Features</b></a>
  &nbsp;&bull;&nbsp;
  <a href="#quick-start"><b>Quick Start</b></a>
  &nbsp;&bull;&nbsp;
  <a href="#where-to-keep-your-resumes"><b>Where to Keep Resumes</b></a>
  &nbsp;&bull;&nbsp;
  <a href="#api-keys--where-to-get-them"><b>API Keys &amp; Setup</b></a>
  &nbsp;&bull;&nbsp;
  <a href="#how-to-use-the-dashboard"><b>Using the Dashboard</b></a>
  &nbsp;&bull;&nbsp;
  <a href="#terminal--ai-agent-usage"><b>Terminal &amp; AI Chat</b></a>
  &nbsp;&bull;&nbsp;
  <a href="#project-structure"><b>Structure</b></a>
  &nbsp;&bull;&nbsp;
  <a href="#privacy--security"><b>Privacy</b></a>
</p>

---

## Features

- **Multi-Portal 48-Hour Job Sync:** Aggregates fresh AI/ML fresher, intern, and junior roles from **LinkedIn**, **Freehire** (50+ ATS platforms including Greenhouse, Lever, Ashby, Workday), **Google Jobs via SerpAPI** (Indeed, Naukri, Internshala, Glassdoor, Foundit), plus **Remotive, Himalayas, Jobicy, and RemoteOK** — automatically deduplicated.
- **Active Feed vs. My Applications + 5-Day Expiry:** Stale unapplied listings automatically expire after 5 days. Clicking **Applied** (or marking Interview / Offer) moves a job to your separate **My Applications** tab and protects it from auto-expiry.
- **On-Demand JD Viewer:** Click **View JD** on any row to fetch and inspect the exact live job description and matched skills — fetched only on click and cached locally (`0` SerpAPI credits).
- **Custom 2-Page Tailored Resume Generator:** One-click **Generate Resume** builds a clean, ATS-safe, strictly 2-page PDF (Deep Navy + Roboto LaTeX layout) tailored to the exact job description using your verified resume facts and optional local **Ollama** rewriting, compiled via standalone **Tectonic**.
- **Credit-Wise Recruiter / Contact Fetcher:** Never calls any contact API during scraping. Clicking **Fetch** on a row finds up to 5 Recruiters, TA/HR, Engineering Managers, ML Leads, or Senior AI/ML Engineers:
  - Uses **SerpAPI** first (1 credit per unique company, cached permanently so repeat jobs at the same company cost `0` credits).
  - Automatically falls back to **Hunter.io Domain Search** **only** when SerpAPI credits are exhausted (or when `SERPAPI_KEY` is unset).
- **Live CSV + Formatted Excel Export (+ Optional Google Sheets):** Syncs `job_search_tracker.csv` to a formatted two-tab Excel workbook (`exports/aiml_fresher_jobs.xlsx` with `Jobs` + `Contacts` tabs) downloadable right from the dashboard.

---

## Quick Start

### 1. Prerequisites

| Tool | Purpose | Installation |
| :--- | :--- | :--- |
| **Python 3.9+** | FastAPI backend, sheet sync, scraper orchestration, PDF tools | Pre-installed on macOS/Linux (`python3 --version`) |
| **[Bun](https://bun.sh)** | Runs the Next.js frontend and portal search CLIs | `curl -fsSL https://bun.sh/install \| bash` |
| **Tectonic** *(auto-handled)* | Fast standalone LaTeX-to-PDF compiler (no 5 GB TeX Live install needed) | Installed automatically or via `brew install tectonic` / Tectonic release binary |
| **[Ollama](https://ollama.com)** *(Optional)* | Local LLM resume bullet tailoring (falls back to deterministic JD keyword tailoring if offline) | Install Ollama, then `ollama pull qwen2.5:14b` (or `qwen3:8b`) |

### 2. Clone & Run One-Command Setup

```bash
git clone https://github.com/Bhuvantejakomera/Job_search_AI.git
cd Job_search_AI
python3 tools/setup_workspace.py
```

`tools/setup_workspace.py` automatically installs Python packages, portal CLIs, Next.js frontend dependencies, standalone **Tectonic** (for 2-page PDF resumes), and creates your private `.env` file.

### 3. Drop Your Current CVs & Build Your Profile (1 Prompt or 1 Command)

1. Put all your existing resume files (`.pdf`, `.docx`, `.txt`, `.md`, or `.tex`) into **`documents/cv/`**.
2. Build your profile in **one step** (same clean 2-page Deep Navy + Roboto resume template automatically applied):
   - **Option A — Antigravity / Claude Code Chat *(Fastest)*:** Open the folder in Antigravity or Claude Code and send this single prompt:
     ```text
     Build my profile from the resumes in documents/cv
     ```
     The agent extracts every resume in `documents/cv/`, populates `documents/cv/candidate_profile.json` + `CLAUDE.md` + `01-candidate-profile.md` (zero fabrication), sets your target roles/location, and compiles + verifies your 2-page `cv/main.pdf`.
   - **Option B — Terminal *(with local Ollama running)*:**
     ```bash
     python3 tools/build_profile.py
     ```
3. *(Optional)* Add your API keys inside **`.env`** (see [API Keys & Where to Get Them](#api-keys--where-to-get-them)).

### 4. Start the Dashboard (2 Terminals)

**Terminal 1 — FastAPI Backend (`http://localhost:8000`):**
```bash
python3 -m uvicorn api.main:app --reload --port 8000
```

**Terminal 2 — Next.js Frontend (`http://localhost:3000`):**
```bash
cd web
bun run dev
```

Open **`http://localhost:3000`** in your browser.

> **Tip (macOS):** If `bun` isn't on your default `PATH`, run `~/.bun/bin/bun run dev`. If port `8000` says `Address already in use`, stop the old process first with `pkill -f "uvicorn api.main:app"`.

---

## Where to Keep Your Resumes

All personal resume files stay **100% local and gitignored** so they are never accidentally pushed to GitHub.

| Path | Gitignored? | What Goes Here |
| :--- | :---: | :--- |
| **`documents/cv/`** | Yes | **Drop all your existing resume PDFs here** (e.g. AI/ML resume, SDE resume, Data Science resume, Security resume). The multi-resume setup and generator read from this folder. |
| **`documents/cv/candidate_profile.json`** | Yes | **Master structured profile** used by the dashboard's **Generate Resume** button (`tools/generate_resume.py`). Copy from [`cv/candidate_profile.example.json`](cv/candidate_profile.example.json) and replace the example identity, education, internships, projects, skills, certifications, and languages with your own verified facts — or let `/setup` in Antigravity / Claude Code build it from your PDFs in `documents/cv/`. |
| **`cv/main.tex`** | Yes | Your canonical LaTeX master CV template used by the `/apply` AI chat workflow (copy from [`cv/main_example.tex`](cv/main_example.tex)). |
| **`cv/main_<job_key>.tex` & `.pdf`** | Yes | Auto-generated, tailored 2-page resumes created when you click **Generate Resume** in the dashboard (or run `/apply`). |
| **`documents/applications/`** | Yes | Archived per-application folders (`<company>_<role>/`) saved by `/apply` and `/interview`. |

> **Rule of thumb:** Put your source PDFs + `candidate_profile.json` inside **`documents/cv/`**. Never edit [`cv/candidate_profile.example.json`](cv/candidate_profile.example.json) or [`cv/main_example.tex`](cv/main_example.tex) with your real phone/email if you plan to push to a public fork.

---

## API Keys & Where to Get Them

### Where to Keep Your Keys (`.env` vs. `.env.example`)

- **`.env.example`** is the **public template** committed to GitHub — keep its values **empty**.
- **`.env`** is your **private local file** (automatically excluded by [`.gitignore`](.gitignore)) — paste all your real API keys here. The backend reads keys **only** from `.env`.

### Recommended Keys & Free Sign-Up Links

| Variable in `.env` | Required? | Free Tier | What It Powers | Where to Get It |
| :--- | :---: | :--- | :--- | :--- |
| **`SERPAPI_KEY`** | Recommended | **250 searches / month** (no credit card) | Live **Indeed, Naukri, Internshala, Glassdoor, Foundit** jobs (1 credit/sync with 6h cooldown) + **Primary Recruiter / ML Lead LinkedIn lookup** (1 credit per unique company, cached forever). | [serpapi.com/manage-api-key](https://serpapi.com/manage-api-key) |
| **`SERPAPI_MONTHLY_BUDGET`** | Optional | Default: `95` *(set `245` for 250/mo plan)* | Local safety cap so you never accidentally burn through your monthly SerpAPI quota. | Set directly in `.env` |
| **`SERPAPI_JOB_COOLDOWN_HOURS`** | Optional | Default: `6` | Prevents repeat **Sync** clicks within 6 hours from spending extra SerpAPI credits (LinkedIn & Freehire still refresh for free). | Set directly in `.env` |
| **`HUNTER_API_KEY`** | Optional (Fallback) | Free tier available | **Automatic fallback** for **Fetch Contacts** (Hunter.io v2 Domain Search for verified work emails). **Activates ONLY when SerpAPI credits are exhausted** (or if `SERPAPI_KEY` is blank). | [hunter.io/api_keys](https://hunter.io/api_keys) |
| **`RAPIDAPI_KEY`** | Optional | 200 req / month (JSearch) | Alternative provider for Indeed / Google Jobs India if you prefer RapidAPI JSearch over SerpAPI. | [rapidapi.com (JSearch)](https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch) |
| **`ADZUNA_APP_ID` + `ADZUNA_APP_KEY`** | Optional | 250 req / day | Secondary fallback job board API for India listings. | [developer.adzuna.com](https://developer.adzuna.com/) |
| **`OLLAMA_BASE_URL` + `OLLAMA_MODEL`** | Optional | **100% Free & Local** | Local LLM resume rewriting (`qwen2.5:14b` default for 24 GB Apple Silicon, or `qwen3:8b` for 8–16 GB RAM). Runs completely offline. | [ollama.com/download](https://ollama.com/download) |
| **`GOOGLE_SHEETS_CREDS` + `GOOGLE_SHEET_ID`** | Optional | Free | Mirrors the `Jobs` and `Contacts` Excel tabs to a live Google Sheet via `gspread`. Leave blank to use local CSV + `.xlsx` only. | [Google Cloud Console (Service Account)](https://console.cloud.google.com/iam-admin/serviceaccounts) |

> **Zero-key mode works too:** Even with **no API keys at all**, **LinkedIn**, **Freehire**, **Remotive**, **Himalayas**, **Jobicy**, **RemoteOK**, **View JD**, **Generate Resume**, and **Download Excel (.xlsx)** all work for free.

### Example `.env`

```env
# Primary jobs (Indeed/Naukri/Internshala/Glassdoor) + primary recruiter lookup
SERPAPI_KEY=your_serpapi_key_here
SERPAPI_MONTHLY_BUDGET=245
SERPAPI_JOB_COOLDOWN_HOURS=6

# Automatic contact fallback — activates ONLY when SerpAPI credits are exhausted
HUNTER_API_KEY=your_hunter_api_key_here

# Optional local Ollama resume tailoring
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:14b
```

### SerpAPI Credit Usage at a Glance

| Action | SerpAPI Credits | Notes |
| :--- | :---: | :--- |
| **Sync Past 2 Days** | **1 credit** *(max once / 6h)* | LinkedIn, Freehire & remote boards cost `0`. Repeat clicks within 6h cost `0`. |
| **View JD** | **0 credits** | SerpAPI jobs come pre-cached; LinkedIn & Freehire use free local CLIs. |
| **Generate Resume** | **0 credits** | Uses cached/free JD + local Ollama + local Tectonic PDF build. |
| **Fetch Contacts** | **1 credit / unique company** | Cached in `exports/contacts_cache.json`. Other jobs at the same company cost `0`. Automatically switches to Hunter.io when SerpAPI hits `0 left`. |

---

## How to Use the Dashboard

1. **Sync Past 2 Days:** Click the top-right sync button to pull fresh 48-hour jobs across all portals, deduplicate them, and refresh `job_search_tracker.csv` + `exports/aiml_fresher_jobs.xlsx`.
2. **Search, Filter & Sort:** Filter by keyword (Role, Company, Location), **Status**, or **Portal**, and sort by **Newest First**, **Most Relevant** (match score), or **Oldest First**.
3. **View JD:** Click **View JD** on any row to inspect the live job description and highlighted matching skills from your profile before applying.
4. **Generate Resume:** Click **Generate Resume** on a row to compile a tailored 2-page PDF matching that exact JD. Once built, click **PDF** to open/download it or the refresh icon to regenerate.
5. **Apply & Track (Split Button + Separate Tabs):**
   - Click the primary **Applied** button on any job to move it immediately from **Active Feed** into the **My Applications** tab (protecting it from the 5-day feed expiry).
   - Click the dropdown arrow on the split button to choose **Shortlisted**, **Interview**, **Offer**, or **Rejected**.
6. **Fetch Recruiters / Senior Employees:** Click **Fetch** on any specific row to look up Recruiters, HR, Engineering Managers, or ML Leads for that company. Click **Copy** on any email/LinkedIn URL or **View All** to open the full contacts drawer.
7. **Download Excel (`.xlsx`):** Click **Download Excel (.xlsx)** anytime to get `exports/aiml_fresher_jobs.xlsx` with clickable job links and both `Jobs` and `Contacts` sheets.

---

## Terminal & AI Agent Usage

### Standalone CLI Tools

```bash
# One-command workspace bootstrap (Python deps + portal CLIs + web deps + Tectonic + .env)
python3 tools/setup_workspace.py

# Extract / build / validate your personal profile from resumes in documents/cv/
python3 tools/build_profile.py --extract
python3 tools/build_profile.py
python3 tools/build_profile.py --validate

# Run the 48-hour multi-portal scraper from the terminal
python3 tools/auto_scrape_2days.py --jobage 2

# Fetch contacts on demand for a single job_key
python3 tools/find_contacts.py --job-key "<job_key>"

# Generate a custom 2-page tailored resume PDF for a single job_key
python3 tools/generate_resume.py --job-key "<job_key>"

# Compile & verify any LaTeX resume or cover letter manually
python3 tools/build_pdf.py cv/main_<company>_<role>.tex
python3 tools/verify_pdf.py cv/main_<company>_<role>.pdf --pages 2 --ascii-dates

# Run backend & sheet tests + supply-chain security checks
python3 -m pytest tests/test_api_and_sheets.py -v
python3 tools/security_guards.py
```

### Conversational AI Workflows (Google Antigravity / Claude Code)

Open this workspace in **Google Antigravity** or **Claude Code** and use slash commands directly in chat:

| Command | What It Does |
| :--- | :--- |
| **`/setup`** | Builds your candidate profile (`CLAUDE.md`, `01-candidate-profile.md`, `documents/cv/candidate_profile.json`) from resumes in `documents/cv/`. |
| **`/scrape`** | Searches portals, deduplicates, scores fit, and presents a shortlist. |
| **`/apply <URL>`** | Evaluates fit, tailors CV & cover letter, compiles PDFs, and runs ATS checks. |
| **`/rank`** | Batch-scores scraped roles against your profile rubric. |
| **`/interview`** | Builds stage-specific STAR talking points and runs mock interview Q&A. |
| **`/outcome`** | Logs interview outcomes/offers and archives submitted application dossiers. |
| **`/upskill`** | Analyzes skill gaps across target JDs and creates a study plan. |

---

## Project Structure

```text
Job_search_AI/
├── api/
│   └── main.py                         # FastAPI server (jobs, sync, contacts, JD, resume, Excel)
├── web/                                # Next.js 15 + TypeScript + Tailwind dashboard (port 3000)
│   └── src/
│       ├── app/                        # App Router entrypoints
│       ├── components/                 # Dashboard, StatusSplitButton, JdDrawer, ContactsDrawer
│       └── lib/                        # API client & TypeScript types
├── tools/
│   ├── setup_workspace.py              # One-command installer (deps + CLIs + Tectonic + .env)
│   ├── build_profile.py                # Multi-resume extractor, Ollama profile builder & validator
│   ├── auto_scrape_2days.py            # Multi-portal 48h scraper + deduplication + JD pre-caching
│   ├── sheet_manager.py                # CSV <-> Excel (.xlsx) <-> Google Sheets + 5-day expiry
│   ├── find_contacts.py                # On-demand SerpAPI + Hunter.io fallback contact fetcher
│   ├── serpapi_budget.py               # Monthly credit budget & 6-hour sync cooldown guard
│   ├── generate_resume.py              # Exact-JD + optional Ollama strict 2-page LaTeX builder
│   ├── build_pdf.py / verify_pdf.py    # Tectonic compiler & ATS/page-count verification
│   ├── job_key.py / scrape_state.py    # Canonical deduplication & state helpers
│   ├── install_portal_clis.py          # Portal CLI dependency installer
│   └── security_guards.py              # Gitignore, permissions & supply-chain checks
├── .agents/skills/                     # Portable Bun portal CLIs (linkedin, freehire, indeed, etc.)
├── .claude/                            # Agent skills & slash commands (/setup, /scrape, /apply, ...)
├── cv/
│   ├── main_example.tex                # Public reference LaTeX CV template
│   └── candidate_profile.example.json  # Public reference profile JSON for Generate Resume
├── cover_letters/                      # Cover letter LaTeX class & example template
├── documents/                          # Local personal workspace (gitignored)
│   ├── cv/                             # Keep your source PDFs + candidate_profile.json here
│   └── applications/                   # Archived application dossiers
├── exports/                            # Auto-generated Excel, JD/contact caches & usage logs (gitignored)
├── tests/test_api_and_sheets.py        # End-to-end backend, budget, fallback & resume tests
├── .env.example                        # Public environment variable template (keep values blank)
├── requirements.txt                    # Python dependencies
└── README.md
```

---

## Privacy & Security

- **Secrets & Personal Files Stay Local:** `.env`, `documents/cv/**`, `documents/applications/**`, `cv/main.tex`, `cv/main_*.*`, `cover_letters/cover_*.*`, `job_search_tracker.csv`, and `exports/` are all excluded in [`.gitignore`](.gitignore) and verified by `python3 tools/security_guards.py`.
- **Zero Hardcoded Identity:** Resume generation reads dynamically from your local `documents/cv/candidate_profile.json` and falls back to the placeholder `cv/candidate_profile.example.json` on fresh clones.
- **Untrusted JD Defense:** External job descriptions are treated strictly as untrusted data (`tools/posting_guard.py` and XML-delimited Ollama prompts) to guard against prompt injection.

---

## License

This project is licensed under the [MIT License](LICENSE).
