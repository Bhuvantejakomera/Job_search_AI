"use client";

import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, Loader2 } from "lucide-react";

const ALL_STATUSES = [
  "Applied",
  "Shortlisted",
  "Interview",
  "Offer",
  "Rejected",
  "New",
] as const;

interface StatusSplitButtonProps {
  currentStatus: string;
  disabled?: boolean;
  isApplicationTab?: boolean;
  onSelect: (nextStatus: string) => void;
}

function getBadgeStyle(status: string): string {
  const s = status.toLowerCase();
  if (s === "applied") return "bg-indigo-50 text-indigo-700 ring-indigo-200";
  if (s === "shortlisted") return "bg-cyan-50 text-cyan-700 ring-cyan-200";
  if (s === "interview" || s === "interviewing")
    return "bg-emerald-50 text-emerald-700 ring-emerald-200";
  if (s === "offer") return "bg-teal-50 text-teal-800 ring-teal-200";
  if (s === "rejected") return "bg-rose-50 text-rose-700 ring-rose-200";
  if (s === "drafted") return "bg-amber-50 text-amber-700 ring-amber-200";
  return "bg-sky-50 text-sky-700 ring-sky-200";
}

function getPrimaryButtonStyle(label: string): string {
  const s = label.toLowerCase();
  if (s === "applied")
    return "border-indigo-200 bg-indigo-600 text-white hover:bg-indigo-700";
  if (s === "interview")
    return "border-emerald-200 bg-emerald-600 text-white hover:bg-emerald-700";
  if (s === "offer")
    return "border-teal-200 bg-teal-600 text-white hover:bg-teal-700";
  return "border-slate-300 bg-white text-slate-800 hover:bg-slate-50";
}

export default function StatusSplitButton({
  currentStatus,
  disabled = false,
  isApplicationTab = false,
  onSelect,
}: StatusSplitButtonProps) {
  const [open, setOpen] = useState(false);
  const [menuPos, setMenuPos] = useState<{ top: number; left: number } | null>(
    null,
  );
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const handleOutside = (e: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(e.target as Node)
      ) {
        setOpen(false);
      }
    };
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    const handleScroll = () => setOpen(false);

    document.addEventListener("mousedown", handleOutside);
    window.addEventListener("keydown", handleEsc);
    window.addEventListener("scroll", handleScroll, true);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      window.removeEventListener("keydown", handleEsc);
      window.removeEventListener("scroll", handleScroll, true);
    };
  }, [open]);

  const toggleMenu = () => {
    if (disabled) return;
    if (!open && containerRef.current) {
      const rect = containerRef.current.getBoundingClientRect();
      const menuHeight = 220;
      const spaceBelow = window.innerHeight - rect.bottom;
      const top =
        spaceBelow < menuHeight && rect.top > menuHeight
          ? rect.top - menuHeight - 4
          : rect.bottom + 4;
      setMenuPos({ top, left: Math.max(8, rect.right - 160) });
    }
    setOpen((prev) => !prev);
  };

  // On Active Feed: default one-click action is "Applied" (moves job to My Applications).
  // On My Applications: primary button shows current stage (e.g., Applied / Interview / Offer)
  // and clicking it opens the stage switcher (or advances Applied -> Interview if clicked? Better: opens menu so you never accidentally mis-click).
  const isAlreadyAppliedStage = [
    "applied",
    "interview",
    "interviewing",
    "offer",
  ].includes(currentStatus.toLowerCase());

  const primaryLabel = isApplicationTab ? currentStatus : "Applied";
  const primaryStyle = isApplicationTab
    ? getPrimaryButtonStyle(currentStatus)
    : "border-indigo-600 bg-indigo-600 text-white hover:bg-indigo-700";

  return (
    <div ref={containerRef} className="inline-flex flex-col items-start gap-1.5">
      {/* Split Button */}
      <div className="inline-flex rounded-lg shadow-sm">
        <button
          type="button"
          disabled={disabled}
          onClick={() => {
            if (isApplicationTab) {
              toggleMenu();
            } else {
              setOpen(false);
              onSelect("Applied");
            }
          }}
          title={
            isApplicationTab
              ? `Current stage: ${currentStatus} (click to change)`
              : "Mark as Applied and move to My Applications"
          }
          className={`inline-flex items-center gap-1.5 rounded-l-lg border px-2.5 py-1.5 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${primaryStyle}`}
        >
          {disabled ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Check className="h-3.5 w-3.5" />
          )}
          {primaryLabel}
        </button>

        <button
          type="button"
          disabled={disabled}
          onClick={toggleMenu}
          aria-haspopup="menu"
          aria-expanded={open}
          aria-label={`Change status from ${currentStatus}`}
          className={`inline-flex items-center rounded-r-lg border border-l-white/25 px-1.5 py-1.5 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${primaryStyle}`}
        >
          <ChevronDown className="h-3.5 w-3.5" />
        </button>
      </div>

      {/* Show current status badge below when on Active Feed so user sees e.g. New / Shortlisted / Rejected */}
      {!isApplicationTab && !isAlreadyAppliedStage && (
        <span
          className={`inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-semibold ring-1 ring-inset ${getBadgeStyle(currentStatus)}`}
        >
          {currentStatus}
        </span>
      )}

      {/* Fixed-position dropdown menu (never clipped by table overflow) */}
      {open && menuPos && (
        <div
          role="menu"
          style={{ top: menuPos.top, left: menuPos.left }}
          className="fixed z-50 w-40 rounded-xl border border-slate-200 bg-white py-1.5 shadow-xl shadow-slate-900/10"
        >
          {ALL_STATUSES.map((opt) => {
            const isActive =
              opt.toLowerCase() === currentStatus.toLowerCase();
            return (
              <button
                key={opt}
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpen(false);
                  if (!isActive) onSelect(opt);
                }}
                className={`flex w-full items-center justify-between px-3 py-1.5 text-left text-xs transition-colors hover:bg-slate-50 ${
                  isActive
                    ? "font-semibold text-indigo-700 bg-indigo-50/60"
                    : "font-medium text-slate-700"
                }`}
              >
                <span>{opt}</span>
                {isActive && <Check className="h-3.5 w-3.5 text-indigo-600" />}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
