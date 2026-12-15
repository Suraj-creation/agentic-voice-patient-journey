import React from "react";
import { Link } from "react-router-dom";

import { cn } from "@/lib/utils";

type Tone = "default" | "success" | "warning" | "danger" | "info";

const valueTone: Record<Tone, string> = {
  default: "text-ink",
  success: "text-success-ink",
  warning: "text-warning-ink",
  danger: "text-danger-ink",
  info: "text-info-ink",
};

/** KPI cell: label above a plain figure (no icon circle, no sparkline). */
export function StatTile({
  label,
  value,
  hint,
  tone = "default",
  to,
}: {
  label: string;
  value: React.ReactNode;
  hint?: string;
  tone?: Tone;
  to?: string;
}) {
  const body = (
    <>
      <div className="text-[13px] font-medium text-ink-3">{label}</div>
      <div className={cn("mt-1 text-stat tabular-nums", valueTone[tone])}>{value}</div>
      {hint && <div className="mt-1 text-caption text-ink-3">{hint}</div>}
    </>
  );
  const cell = "block bg-surface px-5 py-4";
  return to ? (
    <Link to={to} className={cn(cell, "transition-colors hover:bg-brand-50 focus-visible:outline-offset-[-2px]")}>
      {body}
    </Link>
  ) : (
    <div className={cell}>{body}</div>
  );
}

/** One container split by hairlines into equal cells (the strip behind every overview). */
export function StatGrid({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <div
      className={cn(
        "grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line lg:grid-cols-4",
        className
      )}
    >
      {children}
    </div>
  );
}
