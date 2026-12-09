"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowUpDown,
  Briefcase,
  Calendar,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  Download,
  ExternalLink,
  Eye,
  FileText,
  Filter,
  Inbox,
  Loader2,
  MapPin,
  RefreshCw,
  Search,
  Sparkles,
  Users,
  X,
} from "lucide-react";
import {
  downloadExcelExport,
  fetchJobContacts,
  fetchJobDescription,
  fetchJobs,
  generateJobResume,
  getJobResumeUrl,
  syncPast2Days,
  updateJobStatus,
} from "@/lib/api";
import type {
  Contact,
  Job,
  JobBucket,
  JobDescriptionResponse,
  SerpApiUsage,
  SortOption,
  ToastKind,
  ToastMessage,
} from "@/lib/types";
import ContactsDrawer from "./ContactsDrawer";
import JdDrawer from "./JdDrawer";
import StatusSplitButton from "./StatusSplitButton";
import ToastStack from "./ToastStack";

const FEED_STATUS_FILTER_OPTIONS = [
  "All",
  "New",
  "Shortlisted",
  "Rejected",
] as const;

const APPLICATIONS_STATUS_FILTER_OPTIONS = [
  "All",
  "Applied",
  "Interview",
  "Offer",
] as const;

const PORTAL_FILTER_OPTIONS = [
  "All",
  "LinkedIn",
  "Freehire",
  "Indeed",
  "Naukri",
  "Internshala",
  "Glassdoor",
  "Remotive",
  "Himalayas",
  "Jobicy",
  "RemoteOK",
] as const;

const PROTECTED_STATUSES = new Set([
  "applied",
  "interview",
  "interviewing",
  "offer",
]);

function titleCaseStatus(raw: string): string {
  const cleaned = (raw || "New").trim();
  if (!cleaned) return "New";
  return cleaned
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function parseContactsFallback(job: Job): Contact[] {
  if (job.contacts && job.contacts.length > 0) {
    return job.contacts;
  }
  const raw = (job.recruiters_contacts || "").trim();
  if (!raw) return [];

  return raw
    .split(/;|\n/)
    .map((chunk) => chunk.trim())
    .filter(Boolean)
    .map((entry) => {
      // Expected format: "Name (Title) - email_or_url"
      const m = /^(.+?)\s*(?:\(([^)]+)\))?\s*-\s*(\S+)$/.exec(entry);
      if (m) {
        const reach = m[3].trim();
        const isUrl = reach.startsWith("http://") || reach.startsWith("https://");
        return {
          name: m[1].trim(),
          title: (m[2] || "").trim(),
          email: isUrl ? "" : reach,
          linkedin_url: isUrl ? reach : "",
        };
      }
      return { name: entry, title: "", email: "" };
    });
}

function getPortalBadgeStyle(portal: string): string {
  const p = (portal || "").toLowerCase();
  if (p.includes("linkedin")) {
    return "bg-sky-50 text-sky-700 ring-sky-200";
  }
  if (p.includes("freehire")) {
    return "bg-violet-50 text-violet-700 ring-violet-200";
  }
  if (p.includes("indeed")) {
    return "bg-indigo-50 text-indigo-700 ring-indigo-200";
  }
  if (p.includes("naukri")) {
    return "bg-blue-50 text-blue-700 ring-blue-200";
  }
  if (p.includes("internshala")) {
    return "bg-cyan-50 text-cyan-700 ring-cyan-200";
  }
  if (p.includes("glassdoor")) {
    return "bg-green-50 text-green-700 ring-green-200";
  }
  if (p.includes("remotive")) {
    return "bg-emerald-50 text-emerald-700 ring-emerald-200";
  }
  if (p.includes("himalayas")) {
    return "bg-teal-50 text-teal-700 ring-teal-200";
  }
  if (p.includes("jobicy")) {
    return "bg-amber-50 text-amber-700 ring-amber-200";
  }
  if (p.includes("remoteok")) {
    return "bg-rose-50 text-rose-700 ring-rose-200";
  }
  return "bg-slate-100 text-slate-700 ring-slate-200";
}

export default function Dashboard() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [totalJobs, setTotalJobs] = useState(0);
  const [feedCount, setFeedCount] = useState(0);
  const [applicationsCount, setApplicationsCount] = useState(0);
  const [contactsFetchedCount, setContactsFetchedCount] = useState(0);
  const [serpApiUsage, setSerpApiUsage] = useState<SerpApiUsage | null>(null);

  const [activeTab, setActiveTab] = useState<JobBucket>("feed");
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("All");
  const [portalFilter, setPortalFilter] = useState<string>("All");
  const [sortBy, setSortBy] = useState<SortOption>("newest");

  const [loadingJobs, setLoadingJobs] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [downloadingExcel, setDownloadingExcel] = useState(false);
  const [updatingStatusKeys, setUpdatingStatusKeys] = useState<Set<string>>(
    new Set(),
  );
  const [fetchingContactKeys, setFetchingContactKeys] = useState<Set<string>>(
    new Set(),
  );
  const [generatingResumeKeys, setGeneratingResumeKeys] = useState<Set<string>>(
    new Set(),
  );
  const [copiedEmailKey, setCopiedEmailKey] = useState<string | null>(null);

  const [drawerJob, setDrawerJob] = useState<Job | null>(null);
  const [jdJob, setJdJob] = useState<Job | null>(null);
  const [jdData, setJdData] = useState<JobDescriptionResponse | null>(null);
  const [jdLoading, setJdLoading] = useState(false);
  const [jdError, setJdError] = useState<string | null>(null);
  const [toasts, setToasts] = useState<ToastMessage[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);

  const pushToast = useCallback(
    (kind: ToastKind, title: string, description?: string) => {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      setToasts((prev) => [...prev, { id, kind, title, description }]);
      setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== id));
      }, 4500);
    },
    [],
  );

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const loadJobs = useCallback(
    async (opts?: { silent?: boolean }) => {
      if (!opts?.silent) setLoadingJobs(true);
      setLoadError(null);
      try {
        const data = await fetchJobs({
          search: searchQuery,
          status: statusFilter,
          portal: portalFilter,
          sort: sortBy,
          bucket: activeTab,
        });
        setJobs(data.jobs);
        setTotalJobs(data.total);
        if (typeof data.feed_count === "number") {
          setFeedCount(data.feed_count);
        }
        if (typeof data.applications_count === "number") {
          setApplicationsCount(data.applications_count);
        }
        if (data.serpapi_usage) {
          setSerpApiUsage(data.serpapi_usage);
        }
        if (typeof data.contacts_fetched_total === "number") {
          setContactsFetchedCount(data.contacts_fetched_total);
        } else {
          const fallbackCount = data.jobs.reduce(
            (sum, j) => sum + parseContactsFallback(j).length,
            0,
          );
          setContactsFetchedCount(fallbackCount);
        }
      } catch (err) {
        const msg =
          err instanceof Error ? err.message : "Failed to connect to API";
        setLoadError(msg);
      } finally {
        setLoadingJobs(false);
      }
    },
    [searchQuery, statusFilter, portalFilter, sortBy, activeTab],
  );

  useEffect(() => {
    const timer = setTimeout(() => {
      void loadJobs();
    }, 150);
    return () => clearTimeout(timer);
  }, [loadJobs]);

  const handleSyncPast2Days = async () => {
    setSyncing(true);
    try {
      const result = await syncPast2Days();
      await loadJobs({ silent: true });
      const portalSummary = Object.entries(result.portal_counts || {})
        .map(([portal, count]) => `${portal}: ${count}`)
        .join(" · ");
      const warningNote =
        result.warnings && result.warnings.length > 0
          ? ` Note: ${result.warnings[0]}`
          : "";
      pushToast(
        "success",
        result.added_count > 0
          ? `Synced ${result.added_count} new job${result.added_count === 1 ? "" : "s"}`
          : "All caught up — 0 new jobs",
        (portalSummary
          ? `Scanned last 48h (${portalSummary}). Excel updated.`
          : "Scanned last 48h and synced Excel.") + warningNote,
      );
    } catch (err) {
      pushToast(
        "error",
        "Sync failed",
        err instanceof Error ? err.message : "Could not run 48-hour job sync.",
      );
    } finally {
      setSyncing(false);
    }
  };

  const handleDownloadExcel = async () => {
    setDownloadingExcel(true);
    try {
      await downloadExcelExport();
      pushToast(
        "success",
        "Excel downloaded",
        "Saved aiml_fresher_jobs.xlsx with Jobs and Contacts sheets.",
      );
    } catch (err) {
      pushToast(
        "error",
        "Excel download failed",
        err instanceof Error ? err.message : "Could not export workbook.",
      );
    } finally {
      setDownloadingExcel(false);
    }
  };

  const handleStatusChange = async (job: Job, nextStatus: string) => {
    const prevStatus = job.status;
    const movesToApplications =
      activeTab === "feed" && PROTECTED_STATUSES.has(nextStatus.toLowerCase());
    const movesBackToFeed =
      activeTab === "applications" &&
      !PROTECTED_STATUSES.has(nextStatus.toLowerCase());

    setUpdatingStatusKeys((prev) => new Set(prev).add(job.job_key));

    // Optimistic update (remove from current list immediately if it switches bucket)
    if (movesToApplications || movesBackToFeed) {
      setJobs((prev) => prev.filter((item) => item.job_key !== job.job_key));
    } else {
      setJobs((prev) =>
        prev.map((item) =>
          item.job_key === job.job_key ? { ...item, status: nextStatus } : item,
        ),
      );
    }

    try {
      await updateJobStatus(job.job_key, nextStatus);
      await loadJobs({ silent: true });
      if (movesToApplications) {
        pushToast(
          "success",
          `Moved to My Applications (${titleCaseStatus(nextStatus)})`,
          `${job.company} — ${job.role} is now protected from 5-day expiry.`,
        );
      } else if (movesBackToFeed) {
        pushToast(
          "info",
          `Moved back to Active Feed`,
          `${job.company} — ${job.role} marked as ${titleCaseStatus(nextStatus)}.`,
        );
      } else {
        pushToast(
          "success",
          "Status updated",
          `${job.company} — ${job.role} marked as ${titleCaseStatus(nextStatus)}.`,
        );
      }
    } catch (err) {
      await loadJobs({ silent: true });
      pushToast(
        "error",
        "Status update failed",
        err instanceof Error ? err.message : `Could not change from ${prevStatus}.`,
      );
    } finally {
      setUpdatingStatusKeys((prev) => {
        const next = new Set(prev);
        next.delete(job.job_key);
        return next;
      });
    }
  };

  const handleFetchContacts = async (job: Job) => {
    setFetchingContactKeys((prev) => new Set(prev).add(job.job_key));
    try {
      const res = await fetchJobContacts(job.job_key);
      if (res.job) {
        setJobs((prev) =>
          prev.map((item) =>
            item.job_key === job.job_key ? { ...item, ...res.job! } : item,
          ),
        );
      }
      await loadJobs({ silent: true });

      if (res.contacts_count > 0) {
        const viaMsg = res.cached
          ? `Reused cached contacts for ${res.domain} (0 credits spent).`
          : res.provider === "serpapi"
            ? `Found LinkedIn profiles via SerpAPI (1 credit) and cached for ${job.company}.`
            : res.provider === "hunter_fallback"
              ? `SerpAPI credits exhausted — fell back to Hunter.io (${res.domain}) and synced to Excel.`
              : `Fetched via Hunter.io (${res.domain}) and synced to Excel.`;
        pushToast(
          "success",
          `Found ${res.contacts_count} contact${res.contacts_count === 1 ? "" : "s"} for ${job.company}`,
          viaMsg,
        );
      } else {
        const checkedVia =
          res.provider === "hunter_fallback"
            ? `SerpAPI credits exhausted; fell back to Hunter.io (${res.domain}) with no matching roles.`
            : `Checked ${res.domain} for Recruiter, HR, EM, ML Lead, and Senior AI/ML roles.`;
        pushToast(
          "info",
          `No matching contacts found for ${job.company}`,
          checkedVia,
        );
      }
    } catch (err) {
      pushToast(
        "error",
        `Could not fetch contacts for ${job.company}`,
        err instanceof Error ? err.message : "Hunter.io lookup failed.",
      );
    } finally {
      setFetchingContactKeys((prev) => {
        const next = new Set(prev);
        next.delete(job.job_key);
        return next;
      });
    }
  };

  const handleGenerateResume = async (job: Job) => {
    setGeneratingResumeKeys((prev) => new Set(prev).add(job.job_key));
    try {
      const res = await generateJobResume(job.job_key);
      if (res.job) {
        setJobs((prev) =>
          prev.map((item) =>
            item.job_key === job.job_key ? { ...item, ...res.job! } : item,
          ),
        );
      } else {
        await loadJobs({ silent: true });
      }
      const modeLabel =
        res.tailor_mode === "ollama" && res.ollama_model
          ? `Ollama (${res.ollama_model}) + live JD`
          : res.jd_fetched
            ? "Live JD keyword match (Ollama offline)"
            : `${res.track.toUpperCase()} track`;
      const kwPreview =
        res.matched_keywords && res.matched_keywords.length > 0
          ? ` · Matched: ${res.matched_keywords.slice(0, 5).join(", ")}`
          : "";
      pushToast(
        "success",
        `Resume generated (${res.pages} pages)`,
        `${modeLabel} for ${job.company}${kwPreview}.`,
      );
    } catch (err) {
      pushToast(
        "error",
        `Resume generation failed for ${job.company}`,
        err instanceof Error ? err.message : "Could not compile PDF resume.",
      );
    } finally {
      setGeneratingResumeKeys((prev) => {
        const next = new Set(prev);
        next.delete(job.job_key);
        return next;
      });
    }
  };

  const handleViewJd = async (job: Job, refresh = false) => {
    setJdJob(job);
    setJdLoading(true);
    setJdError(null);
    if (!refresh) setJdData(null);
    try {
      const res = await fetchJobDescription(job.job_key, refresh);
      setJdData(res);
    } catch (err) {
      setJdError(
        err instanceof Error ? err.message : "Could not fetch job description.",
      );
    } finally {
      setJdLoading(false);
    }
  };

  const handleCopyEmail = useCallback(
    (email: string, keyId?: string) => {
      if (!email) return;
      if (typeof navigator !== "undefined" && navigator.clipboard) {
        void navigator.clipboard.writeText(email);
      }
      if (keyId) {
        setCopiedEmailKey(keyId);
        setTimeout(() => setCopiedEmailKey(null), 1500);
      }
      pushToast("info", "Copied to clipboard", email);
    },
    [pushToast],
  );

  const hasActiveFilters =
    searchQuery.trim() !== "" ||
    statusFilter !== "All" ||
    portalFilter !== "All" ||
    sortBy !== "newest";

  const drawerContacts = useMemo(
    () => (drawerJob ? parseContactsFallback(drawerJob) : []),
    [drawerJob],
  );

  return (
    <div className="min-h-screen bg-slate-50">
      {/* Top Header Bar */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur-sm">
        <div className="mx-auto flex max-w-7xl flex-col gap-4 px-4 py-4 sm:px-6 lg:flex-row lg:items-center lg:justify-between lg:px-8">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-4">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-slate-900 text-white shadow-sm">
                <Briefcase className="h-5 w-5" />
              </div>
              <div>
                <h1 className="text-lg font-bold tracking-tight text-slate-900 sm:text-xl">
                  Job Search AI — Fresher Tracker
                </h1>
                <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-600">
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-0.5 font-medium text-slate-700">
                    <span className="h-1.5 w-1.5 rounded-full bg-indigo-500" />
                    Total Jobs:{" "}
                    <strong className="font-semibold text-slate-900">
                      {totalJobs}
                    </strong>
                  </span>
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-0.5 font-medium text-emerald-700">
                    <Users className="h-3 w-3" />
                    Contacts Fetched:{" "}
                    <strong className="font-semibold text-emerald-900">
                      {contactsFetchedCount}
                    </strong>
                  </span>
                  {serpApiUsage?.configured && (
                    <span
                      title={`SerpAPI monthly guard (${serpApiUsage.month}): ${serpApiUsage.job_syncs} job syncs, ${serpApiUsage.contact_lookups} contact lookups. ${serpApiUsage.cooldown_hours}h cooldown protects credits.`}
                      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 font-medium ${
                        serpApiUsage.remaining <= 10
                          ? "bg-rose-50 text-rose-700"
                          : serpApiUsage.remaining <= 25
                            ? "bg-amber-50 text-amber-700"
                            : "bg-indigo-50 text-indigo-700"
                      }`}
                    >
                      SerpAPI:{" "}
                      <strong className="font-semibold">
                        {serpApiUsage.remaining}/{serpApiUsage.budget}
                      </strong>{" "}
                      left
                    </span>
                  )}
                </div>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={handleSyncPast2Days}
              disabled={syncing}
              className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {syncing ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <RefreshCw className="h-4 w-4" />
              )}
              {syncing ? "Syncing Past 2 Days..." : "Sync Past 2 Days"}
            </button>

            <button
              type="button"
              onClick={handleDownloadExcel}
              disabled={downloadingExcel}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 shadow-sm transition-all hover:border-slate-400 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {downloadingExcel ? (
                <Loader2 className="h-4 w-4 animate-spin text-slate-500" />
              ) : (
                <Download className="h-4 w-4 text-slate-600" />
              )}
              Download Excel (.xlsx)
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8">
        {/* Bucket Tabs: Active Feed vs My Applications */}
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <div
            role="tablist"
            aria-label="Job lists"
            className="inline-flex rounded-xl border border-slate-200 bg-white p-1 shadow-sm"
          >
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "feed"}
              onClick={() => {
                setActiveTab("feed");
                setStatusFilter("All");
              }}
              className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold transition-all ${
                activeTab === "feed"
                  ? "bg-slate-900 text-white shadow-sm"
                  : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
              }`}
            >
              <Inbox className="h-4 w-4" />
              Active Feed
              <span
                className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
                  activeTab === "feed"
                    ? "bg-white/20 text-white"
                    : "bg-slate-100 text-slate-700"
                }`}
              >
                {feedCount}
              </span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "applications"}
              onClick={() => {
                setActiveTab("applications");
                setStatusFilter("All");
              }}
              className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold transition-all ${
                activeTab === "applications"
                  ? "bg-indigo-600 text-white shadow-sm"
                  : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
              }`}
            >
              <CheckCircle2 className="h-4 w-4" />
              My Applications
              <span
                className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
                  activeTab === "applications"
                    ? "bg-white/20 text-white"
                    : "bg-indigo-50 text-indigo-700"
                }`}
              >
                {applicationsCount}
              </span>
            </button>
          </div>

          <p className="text-xs text-slate-500">
            {activeTab === "feed"
              ? "Fresh postings auto-expire after 5 days. Click Applied to move a job into My Applications."
              : "Protected list — Applied, Interview, and Offer jobs never auto-expire."}
          </p>
        </div>

        {/* Search & Filter Bar */}
        <section
          aria-label="Search and filters"
          className="mb-5 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
        >
          <div className="flex flex-col gap-3 md:flex-row md:items-center">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search by Role, Company, or Location..."
                aria-label="Search by Role, Company, or Location"
                className="w-full rounded-lg border border-slate-300 bg-white py-2 pl-10 pr-9 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery("")}
                  aria-label="Clear search"
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <div className="flex items-center gap-2">
                <Filter className="h-4 w-4 text-slate-400" />
                <label
                  htmlFor="status-filter"
                  className="text-xs font-medium text-slate-600"
                >
                  Status
                </label>
                <select
                  id="status-filter"
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                >
                  {(activeTab === "feed"
                    ? FEED_STATUS_FILTER_OPTIONS
                    : APPLICATIONS_STATUS_FILTER_OPTIONS
                  ).map((opt) => (
                    <option key={opt} value={opt}>
                      {opt}
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex items-center gap-2">
                <label
                  htmlFor="portal-filter"
                  className="text-xs font-medium text-slate-600"
                >
                  Portal
                </label>
                <select
                  id="portal-filter"
                  value={portalFilter}
                  onChange={(e) => setPortalFilter(e.target.value)}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                >
                  {PORTAL_FILTER_OPTIONS.map((opt) => (
                    <option key={opt} value={opt}>
                      {opt}
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex items-center gap-2">
                <ArrowUpDown className="h-4 w-4 text-slate-400" />
                <label
                  htmlFor="sort-filter"
                  className="text-xs font-medium text-slate-600"
                >
                  Sort
                </label>
                <select
                  id="sort-filter"
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value as SortOption)}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                >
                  <option value="newest">Newest First</option>
                  <option value="relevant">Most Relevant</option>
                  <option value="oldest">Oldest First</option>
                </select>
              </div>

              {hasActiveFilters && (
                <button
                  type="button"
                  onClick={() => {
                    setSearchQuery("");
                    setStatusFilter("All");
                    setPortalFilter("All");
                    setSortBy("newest");
                  }}
                  className="rounded-lg px-2.5 py-2 text-xs font-medium text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-800"
                >
                  Reset
                </button>
              )}
            </div>
          </div>
        </section>

        {/* Connection Error Banner */}
        {loadError && (
          <div className="mb-5 flex items-center justify-between gap-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            <span>
              <strong>Backend unavailable:</strong> {loadError}
            </span>
            <button
              type="button"
              onClick={() => void loadJobs()}
              className="rounded-md bg-rose-100 px-3 py-1 text-xs font-semibold text-rose-900 hover:bg-rose-200"
            >
              Retry
            </button>
          </div>
        )}

        {/* Jobs Table */}
        <section
          aria-label="Tracked jobs"
          className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm"
        >
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-left">
              <thead className="bg-slate-50">
                <tr>
                  <th
                    scope="col"
                    className="px-5 py-3.5 text-xs font-semibold uppercase tracking-wider text-slate-500"
                  >
                    Job Details
                  </th>
                  <th
                    scope="col"
                    className="w-36 px-4 py-3.5 text-xs font-semibold uppercase tracking-wider text-slate-500"
                  >
                    Link
                  </th>
                  <th
                    scope="col"
                    className="w-44 px-4 py-3.5 text-xs font-semibold uppercase tracking-wider text-slate-500"
                  >
                    Resume
                  </th>
                  <th
                    scope="col"
                    className="w-40 px-4 py-3.5 text-xs font-semibold uppercase tracking-wider text-slate-500"
                  >
                    Status
                  </th>
                  <th
                    scope="col"
                    className="min-w-[320px] px-5 py-3.5 text-xs font-semibold uppercase tracking-wider text-slate-500"
                  >
                    Recruiters / Senior Employees
                  </th>
                </tr>
              </thead>

              <tbody className="divide-y divide-slate-100 bg-white">
                {loadingJobs ? (
                  <tr>
                    <td
                      colSpan={5}
                      className="px-6 py-16 text-center text-sm text-slate-500"
                    >
                      <div className="inline-flex items-center gap-2.5">
                        <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
                        Loading tracked jobs...
                      </div>
                    </td>
                  </tr>
                ) : jobs.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="px-6 py-16 text-center">
                      <p className="text-sm font-semibold text-slate-800">
                        No matching jobs found
                      </p>
                      <p className="mt-1 text-xs text-slate-500">
                        {hasActiveFilters
                          ? "Try clearing your search or filter selections."
                          : 'Click "Sync Past 2 Days" to discover fresh India AI/ML roles.'}
                      </p>
                    </td>
                  </tr>
                ) : (
                  jobs.map((job) => {
                    const contacts = parseContactsFallback(job);
                    const isFetchingContacts = fetchingContactKeys.has(
                      job.job_key,
                    );
                    const isGeneratingResume = generatingResumeKeys.has(
                      job.job_key,
                    );
                    const isUpdatingStatus = updatingStatusKeys.has(
                      job.job_key,
                    );
                    const currentStatusDisplay = titleCaseStatus(job.status);

                    return (
                      <tr
                        key={job.job_key}
                        className="transition-colors hover:bg-slate-50/80"
                      >
                        {/* Job Details */}
                        <td className="px-5 py-4 align-top">
                          <div className="space-y-1.5">
                            <p className="text-sm font-bold leading-snug text-slate-900">
                              {job.role}
                            </p>
                            <p className="text-sm font-medium text-slate-700">
                              {job.company}
                            </p>
                            <div className="flex flex-wrap items-center gap-2 pt-0.5 text-xs text-slate-500">
                              {job.location && (
                                <span className="inline-flex items-center gap-1">
                                  <MapPin className="h-3.5 w-3.5 text-slate-400" />
                                  {job.location}
                                </span>
                              )}
                              {job.portal && (
                                <span
                                  className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset ${getPortalBadgeStyle(job.portal)}`}
                                >
                                  {job.portal}
                                </span>
                              )}
                              {job.posted_date && (
                                <span className="inline-flex items-center gap-1 text-slate-400">
                                  <Calendar className="h-3 w-3" />
                                  {job.posted_date}
                                </span>
                              )}
                              {typeof job.days_remaining === "number" &&
                                !["applied", "interview", "interviewing", "offer"].includes(
                                  (job.status || "").toLowerCase(),
                                ) && (
                                  <span
                                    title={
                                      job.expires_on
                                        ? `Auto-expires on ${job.expires_on} (5 days after posting)`
                                        : "Auto-expires 5 days after posting"
                                    }
                                    className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset ${
                                      job.days_remaining <= 1
                                        ? "bg-rose-50 text-rose-700 ring-rose-200"
                                        : job.days_remaining <= 2
                                          ? "bg-amber-50 text-amber-700 ring-amber-200"
                                          : "bg-slate-100 text-slate-600 ring-slate-200"
                                    }`}
                                  >
                                    <Clock className="h-3 w-3" />
                                    {job.days_remaining}d left
                                  </span>
                                )}
                              {typeof job.relevance_score === "number" && (
                                <span
                                  className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset ${
                                    job.relevance_score >= 85
                                      ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
                                      : job.relevance_score >= 65
                                        ? "bg-amber-50 text-amber-700 ring-amber-200"
                                        : "bg-slate-100 text-slate-600 ring-slate-200"
                                  }`}
                                >
                                  {job.relevance_score}% match
                                </span>
                              )}
                            </div>
                          </div>
                        </td>

                        {/* Link & View JD */}
                        <td className="px-4 py-4 align-top">
                          <div className="flex flex-col items-start gap-1.5">
                            {job.job_link ? (
                              <a
                                href={job.job_link}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 shadow-sm transition-all hover:border-indigo-300 hover:bg-indigo-50/50 hover:text-indigo-700"
                              >
                                Open Job
                                <ExternalLink className="h-3.5 w-3.5" />
                              </a>
                            ) : (
                              <span className="inline-flex items-center rounded-lg bg-slate-100 px-2.5 py-1.5 text-xs font-medium text-slate-400">
                                No URL
                              </span>
                            )}
                            <button
                              type="button"
                              onClick={() => void handleViewJd(job, false)}
                              className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-medium text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-800"
                            >
                              <Eye className="h-3.5 w-3.5" />
                              View JD
                            </button>
                          </div>
                        </td>

                        {/* Resume */}
                        <td className="px-4 py-4 align-top">
                          {job.has_resume ? (
                            <div className="flex items-center gap-1.5">
                              <a
                                href={getJobResumeUrl(job.job_key)}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50/70 px-2.5 py-1.5 text-xs font-semibold text-emerald-800 transition-all hover:border-emerald-300 hover:bg-emerald-100/80"
                              >
                                <FileText className="h-3.5 w-3.5" />
                                PDF
                              </a>
                              <button
                                type="button"
                                onClick={() => void handleGenerateResume(job)}
                                disabled={isGeneratingResume}
                                title="Regenerate tailored resume"
                                aria-label={`Regenerate resume for ${job.role}`}
                                className="inline-flex items-center rounded-lg border border-slate-200 bg-white p-1.5 text-slate-500 transition-colors hover:border-slate-300 hover:bg-slate-50 hover:text-slate-800 disabled:opacity-50"
                              >
                                {isGeneratingResume ? (
                                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                ) : (
                                  <RefreshCw className="h-3.5 w-3.5" />
                                )}
                              </button>
                            </div>
                          ) : (
                            <button
                              type="button"
                              onClick={() => void handleGenerateResume(job)}
                              disabled={isGeneratingResume}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-900 bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition-all hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
                            >
                              {isGeneratingResume ? (
                                <>
                                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                  Generating...
                                </>
                              ) : (
                                <>
                                  <FileText className="h-3.5 w-3.5" />
                                  Generate Resume
                                </>
                              )}
                            </button>
                          )}
                        </td>

                        {/* Status (Split Button — Applied is default one-click action) */}
                        <td className="px-4 py-4 align-top">
                          <StatusSplitButton
                            currentStatus={currentStatusDisplay}
                            disabled={isUpdatingStatus}
                            isApplicationTab={activeTab === "applications"}
                            onSelect={(nextStatus) =>
                              void handleStatusChange(job, nextStatus)
                            }
                          />
                        </td>

                        {/* Recruiters / Senior Employees */}
                        <td className="px-5 py-4 align-top">
                          {contacts.length === 0 ? (
                            <button
                              type="button"
                              onClick={() => void handleFetchContacts(job)}
                              disabled={isFetchingContacts}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-200 bg-indigo-50/60 px-3 py-1.5 text-xs font-semibold text-indigo-700 transition-all hover:border-indigo-300 hover:bg-indigo-100/70 disabled:cursor-not-allowed disabled:opacity-60"
                            >
                              {isFetchingContacts ? (
                                <>
                                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                  Fetching...
                                </>
                              ) : (
                                <>
                                  <Sparkles className="h-3.5 w-3.5" />
                                  Fetch
                                </>
                              )}
                            </button>
                          ) : (
                            <div className="space-y-2">
                              {contacts.slice(0, 2).map((contact, idx) => {
                                const reachValue =
                                  contact.email || contact.linkedin_url || "";
                                const isLinkedin =
                                  reachValue.startsWith("http://") ||
                                  reachValue.startsWith("https://");
                                const copyId = `${job.job_key}-${reachValue}-${idx}`;
                                return (
                                  <div
                                    key={copyId}
                                    className="flex items-start justify-between gap-2 rounded-lg border border-slate-200/80 bg-slate-50/70 px-3 py-2"
                                  >
                                    <div className="min-w-0">
                                      <p className="truncate text-xs font-semibold text-slate-900">
                                        {contact.name}
                                        {contact.title && (
                                          <span className="font-normal text-slate-500">
                                            {" "}
                                            · {contact.title}
                                          </span>
                                        )}
                                      </p>
                                      {reachValue &&
                                        (isLinkedin ? (
                                          <a
                                            href={reachValue}
                                            target="_blank"
                                            rel="noopener noreferrer"
                                            className="mt-0.5 inline-flex items-center gap-1 truncate text-[11px] font-medium text-sky-700 hover:underline"
                                          >
                                            LinkedIn Profile
                                            <ExternalLink className="h-3 w-3 shrink-0" />
                                          </a>
                                        ) : (
                                          <p className="mt-0.5 truncate font-mono text-[11px] text-slate-600">
                                            {reachValue}
                                          </p>
                                        ))}
                                    </div>
                                    {reachValue && (
                                      <button
                                        type="button"
                                        onClick={() =>
                                          handleCopyEmail(reachValue, copyId)
                                        }
                                        title={`Copy ${reachValue}`}
                                        aria-label={`Copy contact ${reachValue}`}
                                        className="shrink-0 rounded-md p-1.5 text-slate-400 transition-colors hover:bg-white hover:text-slate-700 hover:shadow-sm"
                                      >
                                        {copiedEmailKey === copyId ? (
                                          <Check className="h-3.5 w-3.5 text-emerald-600" />
                                        ) : (
                                          <Copy className="h-3.5 w-3.5" />
                                        )}
                                      </button>
                                    )}
                                  </div>
                                );
                              })}

                              {contacts.length > 2 && (
                                <button
                                  type="button"
                                  onClick={() => setDrawerJob(job)}
                                  className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 transition-colors hover:text-indigo-800 hover:underline"
                                >
                                  View All ({contacts.length})
                                </button>
                              )}
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between border-t border-slate-200 bg-slate-50/70 px-5 py-3 text-xs text-slate-500">
            <span>
              Showing <strong className="text-slate-700">{jobs.length}</strong>{" "}
              of <strong className="text-slate-700">{totalJobs}</strong> jobs
            </span>
            <span>
              On-demand Hunter.io lookup · Auto-synced to{" "}
              <code className="rounded bg-slate-200/70 px-1.5 py-0.5 font-mono text-[11px] text-slate-700">
                exports/aiml_fresher_jobs.xlsx
              </code>
            </span>
          </div>
        </section>
      </main>

      {/* Slide-over drawer when a row has >2 contacts */}
      <ContactsDrawer
        job={drawerJob}
        contacts={drawerContacts}
        onClose={() => setDrawerJob(null)}
        onCopyEmail={(email) => handleCopyEmail(email)}
      />

      {/* Slide-over drawer for inspecting fetched JD on-demand */}
      <JdDrawer
        job={jdJob}
        jd={jdData}
        loading={jdLoading}
        error={jdError}
        onClose={() => setJdJob(null)}
        onRefresh={(job) => void handleViewJd(job, true)}
        onGenerateResume={(job) => void handleGenerateResume(job)}
      />

      {/* Toast notifications */}
      <ToastStack toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
}
