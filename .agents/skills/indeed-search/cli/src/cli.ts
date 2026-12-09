#!/usr/bin/env bun
// Indeed India / Global Job Search CLI.
// Uses documented, sanctioned API providers when configured in `.env`
// (JSearch via RAPIDAPI_KEY, SerpAPI via SERPAPI_KEY, or Adzuna via ADZUNA_APP_ID + ADZUNA_APP_KEY)
// so Indeed listings load reliably without touching or bypassing Indeed's anti-bot walls.
// Falls back to Indeed's public RSS feed if no API key is configured.

interface JobHit {
  id: string
  title: string
  company: string | null
  location: string | null
  date: string | null
  url: string
  via?: string
  publisher?: string
  description?: string
}

function normalizePublisher(raw: string): string {
  const s = (raw || "").replace(/^via\s+/i, "").trim()
  const lower = s.toLowerCase()
  if (lower.includes("naukri")) return "Naukri"
  if (lower.includes("indeed")) return "Indeed"
  if (lower.includes("internshala")) return "Internshala"
  if (lower.includes("glassdoor")) return "Glassdoor"
  if (lower.includes("foundit") || lower.includes("monster")) return "Foundit"
  if (lower.includes("linkedin")) return "LinkedIn"
  if (lower.includes("wellfound") || lower.includes("angel")) return "Wellfound"
  if (lower.includes("instahyre")) return "Instahyre"
  if (lower.includes("shine")) return "Shine"
  return s || "Indeed"
}

function parseRelativePostedDate(raw: string | undefined | null): string {
  const today = new Date()
  if (!raw) return today.toISOString().slice(0, 10)
  const s = raw.toLowerCase().trim()
  if (/^\d{4}-\d{2}-\d{2}/.test(s)) return s.slice(0, 10)
  const daysMatch = /(\d+)\s*day/.exec(s)
  if (daysMatch) {
    const d = new Date(today.getTime() - parseInt(daysMatch[1], 10) * 86400 * 1000)
    return d.toISOString().slice(0, 10)
  }
  if (s.includes("yesterday")) {
    const d = new Date(today.getTime() - 86400 * 1000)
    return d.toISOString().slice(0, 10)
  }
  return today.toISOString().slice(0, 10)
}

function parseFlags(argv: string[]): Record<string, string | boolean | string[]> {
  const flags: Record<string, string | boolean | string[]> = { _: [] }
  const alias: Record<string, string> = { q: "query", l: "location", n: "limit" }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a.startsWith("-")) {
      const key = alias[a.replace(/^-+/, "")] ?? a.replace(/^-+/, "")
      const next = argv[i + 1]
      if (next === undefined || next.startsWith("-")) {
        flags[key] = true
      } else {
        flags[key] = next
        i++
      }
    } else {
      ;(flags._ as string[]).push(a)
    }
  }
  return flags
}

function decodeXml(text: string): string {
  return text
    .replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, "$1")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ")
    .trim()
}

function extractTag(block: string, tag: string): string {
  const re = new RegExp(`<${tag}[^>]*>([\\s\\S]*?)<\\/${tag}>`, "i")
  const m = re.exec(block)
  return m ? decodeXml(m[1]) : ""
}

function parseDateIso(raw: string | undefined | null): string | null {
  if (!raw) return null
  if (/^\d{4}-\d{2}-\d{2}/.test(raw)) return raw.slice(0, 10)
  const parsed = new Date(raw)
  if (Number.isNaN(parsed.getTime())) return null
  return parsed.toISOString().slice(0, 10)
}

function isWithinDays(isoDate: string | null, maxDays: number): boolean {
  if (!isoDate || !Number.isInteger(maxDays) || maxDays <= 0) return true
  const posted = new Date(`${isoDate}T00:00:00Z`).getTime()
  if (Number.isNaN(posted)) return true
  const cutoff = Date.now() - (maxDays + 1) * 86400 * 1000
  return posted >= cutoff
}

function parseRssItems(xml: string, fallbackLocation: string): JobHit[] {
  const items: JobHit[] = []
  const itemRe = /<item>([\s\S]*?)<\/item>/gi
  let match: RegExpExecArray | null
  while ((match = itemRe.exec(xml)) !== null) {
    const chunk = match[1]
    const rawTitle = extractTag(chunk, "title")
    const link = extractTag(chunk, "link")
    const source = extractTag(chunk, "source")
    const pubDate = parseDateIso(extractTag(chunk, "pubDate"))
    if (!rawTitle || !link) continue

    const parts = rawTitle.split(" - ").map((p) => p.trim()).filter(Boolean)
    const title = parts[0] || rawTitle
    const company = source || (parts.length >= 2 ? parts[1] : null)
    const location = parts.length >= 3 ? parts.slice(2).join(" - ") : fallbackLocation || null
    const jkMatch = /[?&]jk=([a-zA-Z0-9]+)/.exec(link)
    const id = jkMatch ? jkMatch[1] : link.slice(-16)

    items.push({ id, title, company, location, date: pubDate, url: link, via: "rss" })
  }
  return items
}

/** Provider 1: JSearch (RapidAPI) — official Google for Jobs aggregator returning live Indeed India listings */
async function searchViaJSearch(
  query: string,
  location: string,
  jobage: number,
  limit: number,
  apiKey: string,
): Promise<{ results: JobHit[]; warning?: string }> {
  const datePosted = jobage <= 1 ? "today" : jobage <= 3 ? "3days" : jobage <= 7 ? "week" : "month"
  const country = location.toLowerCase().includes("india") ? "in" : "us"
  const params = new URLSearchParams({
    query: `${query} in ${location}`,
    page: "1",
    num_pages: "2",
    country,
    date_posted: datePosted,
  })
  const res = await fetch(`https://jsearch.p.rapidapi.com/search?${params.toString()}`, {
    headers: {
      "X-RapidAPI-Key": apiKey,
      "X-RapidAPI-Host": "jsearch.p.rapidapi.com",
    },
    signal: AbortSignal.timeout(15000),
  })
  if (!res.ok) {
    return { results: [], warning: `JSearch API error (HTTP ${res.status}): ${res.statusText}` }
  }
  const body = (await res.json()) as { data?: Array<Record<string, unknown>> }
  const rows = Array.isArray(body?.data) ? body.data : []

  // Prioritize Indeed-published jobs first, then other India boards if fewer than limit
  const sorted = [...rows].sort((a, b) => {
    const aIndeed = String(a.job_publisher || "").toLowerCase().includes("indeed") ? 0 : 1
    const bIndeed = String(b.job_publisher || "").toLowerCase().includes("indeed") ? 0 : 1
    return aIndeed - bIndeed
  })

  const hits: JobHit[] = []
  for (const r of sorted) {
    const title = String(r.job_title || "").trim()
    const company = String(r.employer_name || "").trim() || null
    const url = String(r.job_apply_link || r.job_google_link || "").trim()
    if (!title || !url) continue
    const postedIso = parseDateIso(String(r.job_posted_at_datetime_utc || ""))
    if (!isWithinDays(postedIso, jobage)) continue
    const city = String(r.job_city || "").trim()
    const state = String(r.job_state || "").trim()
    const countryName = String(r.job_country || "").trim()
    const loc = [city, state, countryName].filter(Boolean).join(", ") || location
    hits.push({
      id: String(r.job_id || url.slice(-16)),
      title,
      company,
      location: loc,
      date: postedIso,
      url,
      via: `jsearch:${String(r.job_publisher || "Indeed")}`,
    })
    if (hits.length >= limit) break
  }
  return { results: hits }
}

/** Provider 2: SerpAPI (`google_jobs`) — official Google Jobs API returning live Indeed India listings */
async function searchViaSerpApi(
  query: string,
  location: string,
  jobage: number,
  limit: number,
  apiKey: string,
): Promise<{ results: JobHit[]; warning?: string }> {
  const chips = jobage <= 1 ? "date_posted:today" : jobage <= 3 ? "date_posted:3days" : "date_posted:week"
  const params = new URLSearchParams({
    engine: "google_jobs",
    q: query,
    location,
    gl: location.toLowerCase().includes("india") ? "in" : "us",
    chips,
    api_key: apiKey,
  })
  const res = await fetch(`https://serpapi.com/search.json?${params.toString()}`, {
    signal: AbortSignal.timeout(15000),
  })
  if (!res.ok) {
    return { results: [], warning: `SerpAPI error (HTTP ${res.status}): ${res.statusText}` }
  }
  const body = (await res.json()) as { jobs_results?: Array<Record<string, unknown>> }
  const rows = Array.isArray(body?.jobs_results) ? body.jobs_results : []

  const hits: JobHit[] = []
  for (const r of rows) {
    const title = String(r.title || "").trim()
    const company = String(r.company_name || "").trim() || null
    const applyOptions = Array.isArray(r.apply_options) ? (r.apply_options as Array<Record<string, unknown>>) : []
    const preferredOpt =
      applyOptions.find((o) => /indeed|naukri|internshala|glassdoor/i.test(String(o.title || ""))) ||
      applyOptions[0]
    const url = String(preferredOpt?.link || r.share_link || "").trim()
    if (!title || !url) continue
    const ext = (r.detected_extensions || {}) as Record<string, unknown>
    const postedDate = parseRelativePostedDate(String(ext.posted_at || ""))
    const publisher = normalizePublisher(String(preferredOpt?.title || r.via || "Indeed"))
    const description = String(r.description || "").trim()
    hits.push({
      id: String(r.job_id || url.slice(-16)),
      title,
      company,
      location: String(r.location || location),
      date: postedDate,
      url,
      via: `serpapi:${publisher}`,
      publisher,
      ...(description ? { description } : {}),
    })
    if (hits.length >= limit) break
  }
  return { results: hits }
}

/** Provider 3: Adzuna India API — official free API aggregating Indeed & Indian job boards */
async function searchViaAdzuna(
  query: string,
  location: string,
  jobage: number,
  limit: number,
  appId: string,
  appKey: string,
): Promise<{ results: JobHit[]; warning?: string }> {
  const country = location.toLowerCase().includes("india") ? "in" : "us"
  const params = new URLSearchParams({
    app_id: appId,
    app_key: appKey,
    results_per_page: String(Math.min(Math.max(limit, 1), 50)),
    what: query,
    max_days_old: String(Math.max(jobage, 1)),
    "content-type": "application/json",
  })
  const res = await fetch(`https://api.adzuna.com/v1/api/jobs/${country}/search/1?${params.toString()}`, {
    signal: AbortSignal.timeout(15000),
  })
  if (!res.ok) {
    return { results: [], warning: `Adzuna API error (HTTP ${res.status}): ${res.statusText}` }
  }
  const body = (await res.json()) as { results?: Array<Record<string, unknown>> }
  const rows = Array.isArray(body?.results) ? body.results : []

  const hits: JobHit[] = []
  for (const r of rows) {
    const title = String(r.title || "").trim()
    const compObj = r.company as Record<string, unknown> | undefined
    const locObj = r.location as Record<string, unknown> | undefined
    const company = String(compObj?.display_name || "").trim() || null
    const loc = String(locObj?.display_name || location).trim()
    const url = String(r.redirect_url || "").trim()
    if (!title || !url) continue
    hits.push({
      id: String(r.id || url.slice(-16)),
      title,
      company,
      location: loc,
      date: parseDateIso(String(r.created || "")),
      url,
      via: "adzuna",
    })
    if (hits.length >= limit) break
  }
  return { results: hits }
}

async function main(): Promise<number> {
  const flags = parseFlags(process.argv.slice(2))
  const cmd = (flags._ as string[])[0]
  if (!cmd || flags.help || flags.h) {
    process.stdout.write(
      `indeed-cli — search Indeed India/Global job listings\n\n` +
        `USAGE\n  bun run src/cli.ts search --query "<keywords>" --location "India" [--jobage 2] [--limit 15] [--format json|table]\n\n` +
        `API PROVIDERS (set any one in .env for reliable Indeed access):\n` +
        `  RAPIDAPI_KEY                   JSearch API (RapidAPI free tier — returns live Indeed India jobs)\n` +
        `  SERPAPI_KEY                    SerpAPI Google Jobs (free tier — returns live Indeed India jobs)\n` +
        `  ADZUNA_APP_ID + ADZUNA_APP_KEY Adzuna India API (free tier — aggregates India portals)\n`,
    )
    return flags.help || flags.h ? 0 : 1
  }
  if (cmd !== "search") {
    process.stderr.write(JSON.stringify({ error: `Unknown command "${cmd}"`, code: "BAD_CMD" }) + "\n")
    return 1
  }

  const query = typeof flags.query === "string" ? flags.query.trim() : "AI ML Engineer"
  const location = typeof flags.location === "string" ? flags.location.trim() : "India"
  const jobage = typeof flags.jobage === "string" ? parseInt(flags.jobage, 10) : 2
  const limit = typeof flags.limit === "string" ? parseInt(flags.limit, 10) : 15
  const fmt = typeof flags.format === "string" ? flags.format : "json"
  const safeLimit = Number.isInteger(limit) && limit > 0 ? limit : 15
  const safeAge = Number.isInteger(jobage) && jobage > 0 ? jobage : 2

  const rapidApiKey = (process.env.RAPIDAPI_KEY || "").trim()
  const serpApiKey = (process.env.SERPAPI_KEY || "").trim()
  const adzunaAppId = (process.env.ADZUNA_APP_ID || "").trim()
  const adzunaAppKey = (process.env.ADZUNA_APP_KEY || "").trim()

  let results: JobHit[] = []
  let warning: string | undefined
  let provider = "rss"

  try {
    if (rapidApiKey) {
      provider = "jsearch"
      const out = await searchViaJSearch(query, location, safeAge, safeLimit, rapidApiKey)
      results = out.results
      warning = out.warning
    } else if (serpApiKey) {
      provider = "serpapi"
      const out = await searchViaSerpApi(query, location, safeAge, safeLimit, serpApiKey)
      results = out.results
      warning = out.warning
    } else if (adzunaAppId && adzunaAppKey) {
      provider = "adzuna"
      const out = await searchViaAdzuna(query, location, safeAge, safeLimit, adzunaAppId, adzunaAppKey)
      results = out.results
      warning = out.warning
    } else {
      // Fallback: try Indeed's public RSS feed without bypassing any anti-bot challenge
      const host = location.toLowerCase().includes("india") ? "https://in.indeed.com" : "https://www.indeed.com"
      const params = new URLSearchParams({ q: query, l: location, fromage: String(safeAge) })
      const res = await fetch(`${host}/rss?${params.toString()}`, {
        headers: {
          "User-Agent": "Mozilla/5.0 (compatible; JobSearchAI-IndeedCLI/1.0)",
          Accept: "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
        },
        redirect: "follow",
        signal: AbortSignal.timeout(12000),
      })
      if (!res.ok) {
        warning =
          `Indeed public RSS returned HTTP ${res.status}. Add a free RAPIDAPI_KEY (JSearch), ` +
          `SERPAPI_KEY, or ADZUNA_APP_ID + ADZUNA_APP_KEY to .env to fetch live Indeed India jobs reliably.`
      } else {
        const body = await res.text()
        if (!body.includes("<item>") && /captcha|cloudflare|just a moment|verify you are human/i.test(body)) {
          warning =
            "Indeed presented an anti-bot challenge. Add a free RAPIDAPI_KEY (JSearch), " +
            "SERPAPI_KEY, or ADZUNA_APP_ID + ADZUNA_APP_KEY to .env for official API access."
        } else {
          results = parseRssItems(body, location).slice(0, safeLimit)
        }
      }
    }
  } catch (err) {
    warning = `Indeed (${provider}) request failed: ${err instanceof Error ? err.message : String(err)}`
  }

  if (fmt === "table") {
    if (results.length === 0) {
      process.stdout.write((warning ? `No results (${warning})` : "No results.") + "\n")
    } else {
      for (const r of results) {
        process.stdout.write(`${r.title} | ${r.company ?? "—"} | ${r.location ?? "—"} | ${r.date ?? "—"} | ${r.url}\n`)
      }
    }
  } else {
    process.stdout.write(
      JSON.stringify(
        { meta: { count: results.length, provider, ...(warning ? { warning } : {}) }, results },
        null,
        2,
      ) + "\n",
    )
  }
  return 0
}

main()
  .then((code) => process.exit(code))
  .catch((e) => {
    process.stderr.write(
      JSON.stringify({ error: e instanceof Error ? e.message : String(e), code: "INTERNAL_ERROR" }) + "\n",
    )
    process.exit(1)
  })
