import React from "react";

import { cn } from "@/lib/utils";

/**
 * Scrollable bordered table shell. Render <thead>/<tbody> as children; styling lives in
 * `.data-table` (src/index.css). Give numeric cells className="num".
 */
export function DataTable({
  caption,
  className,
  children,
}: {
  caption: string;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <div
      className={cn("overflow-x-auto rounded-xl border border-line bg-surface", className)}
      tabIndex={0}
      role="region"
      aria-label={caption}
    >
      <table className="data-table">
        <caption className="sr-only">{caption}</caption>
        {children}
      </table>
    </div>
  );
}
