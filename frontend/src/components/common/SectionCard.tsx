import React from "react";

import { cn } from "@/lib/utils";

/** Titled card. `flush` removes body padding for tables and lists. */
export function SectionCard({
  title,
  description,
  action,
  flush = false,
  className,
  bodyClassName,
  children,
}: {
  title?: string;
  description?: React.ReactNode;
  action?: React.ReactNode;
  flush?: boolean;
  className?: string;
  bodyClassName?: string;
  children: React.ReactNode;
}) {
  return (
    <section className={cn("rounded-xl border border-line bg-surface", className)}>
      {(title || action) && (
        <div className="flex flex-wrap items-start justify-between gap-3 px-5 pb-3 pt-4">
          <div className="min-w-0">
            {title && <h2 className="text-heading text-ink">{title}</h2>}
            {description && <p className="mt-0.5 text-sm text-ink-3">{description}</p>}
          </div>
          {action && <div className="shrink-0">{action}</div>}
        </div>
      )}
      <div className={cn(flush ? "" : "px-5 pb-5", !title && !action && !flush && "pt-5", bodyClassName)}>
        {children}
      </div>
    </section>
  );
}
