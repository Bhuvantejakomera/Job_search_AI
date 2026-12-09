"use client";

import { useEffect, useState } from "react";
import { Building2, Check, Copy, ExternalLink, Mail, ShieldCheck, X } from "lucide-react";
import type { Contact, Job } from "@/lib/types";

interface ContactsDrawerProps {
  job: Job | null;
  contacts: Contact[];
  onClose: () => void;
  onCopyEmail: (email: string) => void;
}

export default function ContactsDrawer({
  job,
  contacts,
  onClose,
  onCopyEmail,
}: ContactsDrawerProps) {
  const [copiedEmail, setCopiedEmail] = useState<string | null>(null);
  const [copiedAll, setCopiedAll] = useState(false);

  useEffect(() => {
    if (!job) return;
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [job, onClose]);

  if (!job) return null;

  const handleCopyOne = (email: string) => {
    onCopyEmail(email);
    setCopiedEmail(email);
    setTimeout(() => setCopiedEmail(null), 1500);
  };

  const handleCopyAll = () => {
    const allContacts = contacts
      .map((c) => c.email || c.linkedin_url)
      .filter(Boolean)
      .join(", ");
    if (!allContacts) return;
    onCopyEmail(allContacts);
    setCopiedAll(true);
    setTimeout(() => setCopiedAll(false), 1500);
  };

  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-slate-900/30 backdrop-blur-[1px] transition-opacity"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* Drawer panel */}
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={`Contacts for ${job.company}`}
        className="relative z-10 flex h-full w-full max-w-md flex-col bg-white shadow-2xl"
      >
        <div className="flex items-start justify-between border-b border-slate-200 px-6 py-5">
          <div className="min-w-0 pr-4">
            <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wider text-indigo-600">
              <Building2 className="h-3.5 w-3.5" />
              <span className="truncate">{job.company}</span>
            </div>
            <h2 className="mt-1 text-base font-semibold text-slate-900">
              Recruiters &amp; Senior Employees ({contacts.length})
            </h2>
            <p className="mt-0.5 truncate text-xs text-slate-500">{job.role}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close contacts drawer"
            className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto px-6 py-5">
          {contacts.map((contact, idx) => {
            const reachValue = contact.email || contact.linkedin_url || "";
            const isUrl =
              reachValue.startsWith("http://") ||
              reachValue.startsWith("https://");
            return (
              <div
                key={`${reachValue}-${idx}`}
                className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 transition-colors hover:border-slate-300"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-slate-900">
                      {contact.name || "Unknown"}
                    </p>
                    {contact.title && (
                      <p className="mt-0.5 text-xs text-slate-600">
                        {contact.title}
                      </p>
                    )}
                  </div>
                  {contact.confidence !== undefined &&
                    contact.confidence !== "" && (
                      <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700 ring-1 ring-inset ring-emerald-200">
                        <ShieldCheck className="h-3 w-3" />
                        {typeof contact.confidence === "number"
                          ? `${contact.confidence}%`
                          : contact.confidence}
                      </span>
                    )}
                </div>

                {reachValue && (
                  <div className="mt-3 flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2">
                    <div className="flex min-w-0 items-center gap-2 text-xs text-slate-700">
                      {isUrl ? (
                        <ExternalLink className="h-3.5 w-3.5 shrink-0 text-sky-600" />
                      ) : (
                        <Mail className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                      )}
                      {isUrl ? (
                        <a
                          href={reachValue}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="truncate font-medium text-sky-700 hover:underline"
                        >
                          {reachValue}
                        </a>
                      ) : (
                        <span className="truncate font-mono">{reachValue}</span>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() => handleCopyOne(reachValue)}
                      className="inline-flex shrink-0 items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900"
                      title="Copy contact"
                    >
                      {copiedEmail === reachValue ? (
                        <>
                          <Check className="h-3.5 w-3.5 text-emerald-600" />
                          <span className="text-emerald-600">Copied</span>
                        </>
                      ) : (
                        <>
                          <Copy className="h-3.5 w-3.5" />
                          <span>Copy</span>
                        </>
                      )}
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>

        <div className="flex items-center justify-between border-t border-slate-200 bg-slate-50 px-6 py-4">
          <button
            type="button"
            onClick={handleCopyAll}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 shadow-sm transition-colors hover:bg-slate-50"
          >
            {copiedAll ? (
              <>
                <Check className="h-3.5 w-3.5 text-emerald-600" />
                Copied All Emails
              </>
            ) : (
              <>
                <Copy className="h-3.5 w-3.5" />
                Copy All Emails
              </>
            )}
          </button>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-slate-800"
          >
            Done
          </button>
        </div>
      </aside>
    </div>
  );
}
