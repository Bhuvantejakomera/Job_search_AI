"use client";

import { useEffect } from "react";
import {
  Building2,
  Database,
  ExternalLink,
  FileText,
  Loader2,
  RefreshCw,
  Sparkles,
  X,
} from "lucide-react";
import type { Job, JobDescriptionResponse } from "@/lib/types";

interface JdDrawerProps {
  job: Job | null;
  jd: JobDescriptionResponse | null;
  loading: boolean;
  error: string | null;
  onClose: () => void;
  onRefresh: (job: Job) => void;
  onGenerateResume: (job: Job) => void;
}

export default function JdDrawer({
  job,
  jd,
  loading,
  error,
  onClose,
  onRefresh,
  onGenerateResume,
}: JdDrawerProps) {
  useEffect(() => {
    if (!job) return;
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [job, onClose]);

  if (!job) return null;

  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-slate-900/30 backdrop-blur-[1px] transition-opacity"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* Slide-over panel */}
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={`Job description for ${job.role} at ${job.company}`}
        className="relative z-10 flex h-full w-full max-w-2xl flex-col bg-white shadow-2xl"
      >
        {/* Header */}
        <div className="flex items-start justify-between border-b border-slate-200 px-6 py-5">
          <div className="min-w-0 pr-4">
            <div className="flex flex-wrap items-center gap-2 text-xs font-medium text-indigo-600">
              <span className="inline-flex items-center gap-1 uppercase tracking-wider">
                <Building2 className="h-3.5 w-3.5" />
                {job.company}
              </span>
              {jd && (
                <>
                  <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                    <Database className="h-3 w-3" />
                    {jd.source}
                  </span>
                  <span
                    className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ${
                      jd.cached
                        ? "bg-emerald-50 text-emerald-700"
                        : "bg-sky-50 text-sky-700"
                    }`}
                  >
                    {jd.cached ? "Cached" : "Fetched live"}
                  </span>
                </>
              )}
            </div>
            <h2 className="mt-1 text-base font-bold text-slate-900">
              {job.role}
            </h2>
            <p className="mt-0.5 text-xs text-slate-500">
              {job.location || "India"} · {job.portal || "Direct"}
              {jd ? ` · ${jd.char_count.toLocaleString()} chars` : ""}
            </p>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => onRefresh(job)}
              disabled={loading}
              title="Re-fetch live JD from portal"
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-50 hover:text-slate-900 disabled:opacity-50"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
              />
              Refetch
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close JD drawer"
              className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {loading ? (
            <div className="flex flex-col items-center justify-center py-20 text-center">
              <Loader2 className="h-6 w-6 animate-spin text-indigo-600" />
              <p className="mt-3 text-sm font-medium text-slate-700">
                Fetching exact Job Description...
              </p>
              <p className="mt-1 text-xs text-slate-500">
                On-demand lookup (cached locally afterward so reloads stay instant).
              </p>
            </div>
          ) : error ? (
            <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
              <strong>Could not fetch JD:</strong> {error}
            </div>
          ) : jd ? (
            <>
              {/* Matched Keywords */}
              <div>
                <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <Sparkles className="h-3.5 w-3.5 text-indigo-500" />
                  Matched Against Your Resumes ({jd.matched_keywords.length})
                </h3>
                {jd.matched_keywords.length > 0 ? (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {jd.matched_keywords.map((kw) => (
                      <span
                        key={kw}
                        className="inline-flex items-center rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-medium text-indigo-700 ring-1 ring-inset ring-indigo-200"
                      >
                        {kw}
                      </span>
                    ))}
                  </div>
                ) : (
                  <p className="mt-1.5 text-xs text-slate-500">
                    No direct keyword matches detected in the fetched text.
                  </p>
                )}
              </div>

              {/* Portal-provided skills if any (e.g. Freehire) */}
              {jd.skills.length > 0 && (
                <div>
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Portal Skill Tags ({jd.skills.length})
                  </h3>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {jd.skills.map((sk) => (
                      <span
                        key={sk}
                        className="inline-flex items-center rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700"
                      >
                        {sk}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {/* Full JD Text */}
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Extracted Job Description
                </h3>
                {jd.description ? (
                  <div className="mt-2 whitespace-pre-wrap rounded-xl border border-slate-200 bg-slate-50/70 p-4 font-sans text-xs leading-relaxed text-slate-800">
                    {jd.description}
                  </div>
                ) : (
                  <div className="mt-2 rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-800">
                    No JD text could be extracted from this URL (the posting may
                    require login, be expired, or have no public URL). Resume
                    generation will tailor using the job title and track instead.
                  </div>
                )}
              </div>
            </>
          ) : null}
        </div>

        {/* Footer */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 bg-slate-50 px-6 py-4">
          <div className="flex items-center gap-2">
            {job.job_link && (
              <a
                href={job.job_link}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 shadow-sm transition-colors hover:bg-slate-50"
              >
                Open Posting
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
            )}
            <button
              type="button"
              onClick={() => {
                onClose();
                onGenerateResume(job);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-slate-800"
            >
              <FileText className="h-3.5 w-3.5" />
              Generate Tailored Resume
            </button>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg px-3.5 py-2 text-xs font-semibold text-slate-600 transition-colors hover:bg-slate-200/70 hover:text-slate-900"
          >
            Close
          </button>
        </div>
      </aside>
    </div>
  );
}
