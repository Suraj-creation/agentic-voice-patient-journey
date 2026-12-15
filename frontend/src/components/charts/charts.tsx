import React from "react";

import { cn } from "@/lib/utils";

/**
 * Hand-rolled charts for the admin dashboard (no chart library).
 * One hue (brand teal) for magnitude, thin marks with a 4px rounded data end on the baseline,
 * recessive grid, hover/focus tooltip on every mark, and a table view for screen readers.
 */

export interface Point {
  label: string;
  value: number;
  /** Longer label for the tooltip and table (for example the full date). */
  full?: string;
}

function TableView({ title, data, unit }: { title: string; data: Point[]; unit: string }) {
  return (
    <details className="mt-3 text-sm">
      <summary className="cursor-pointer text-caption font-semibold text-brand-800">View as table</summary>
      <table className="mt-2 w-full text-left text-sm">
        <caption className="sr-only">{title}</caption>
        <thead>
          <tr className="text-caption text-ink-3">
            <th scope="col" className="py-1 pr-4 font-semibold">Category</th>
            <th scope="col" className="py-1 text-right font-semibold">{unit}</th>
          </tr>
        </thead>
        <tbody>
          {data.map((d) => (
            <tr key={d.label} className="border-t border-line">
              <th scope="row" className="py-1 pr-4 font-normal">{d.full ?? d.label}</th>
              <td className="py-1 text-right tabular-nums">{d.value}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

function niceMax(max: number): number {
  if (max <= 4) return Math.max(max, 1);
  const pow = 10 ** Math.floor(Math.log10(max));
  const n = max / pow;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * pow;
}

/** Vertical columns over time. Labels every `labelEvery` columns; every column has a tooltip. */
export function ColumnChart({ title, data, unit = "Count", labelEvery = 1 }: { title: string; data: Point[]; unit?: string; labelEvery?: number }) {
  const top = niceMax(Math.max(0, ...data.map((d) => d.value)));
  const ticks = [top, top / 2, 0];
  const total = data.reduce((t, d) => t + d.value, 0);
  return (
    <figure aria-label={title} className="m-0">
      {total === 0 ? (
        <p className="py-10 text-center text-sm text-ink-3">No data in this period.</p>
      ) : (
        <div className="flex gap-2">
          <div className="flex h-44 flex-col justify-between pb-6 text-right text-caption tabular-nums text-ink-3" aria-hidden="true">
            {ticks.map((t) => (
              <span key={t}>{Number.isInteger(t) ? t : t.toFixed(1)}</span>
            ))}
          </div>
          <div className="relative min-w-0 flex-1">
            <div className="pointer-events-none absolute inset-x-0 top-0 flex h-[calc(11rem-1.5rem)] flex-col justify-between" aria-hidden="true">
              {ticks.map((t) => (
                <div key={t} className="border-t border-line" />
              ))}
            </div>
            <div className="relative flex h-44 items-end gap-[3px] sm:gap-1.5" role="list">
              {data.map((d, i) => (
                <div key={d.label + i} role="listitem" tabIndex={0} aria-label={`${d.full ?? d.label}: ${d.value}`} className="group relative flex h-full min-w-0 flex-1 flex-col justify-end outline-offset-2">
                  <div className="flex flex-1 items-end">
                    <div
                      className="w-full rounded-t-[4px] bg-brand-700 transition-colors group-hover:bg-brand-900 group-focus-visible:bg-brand-900"
                      style={{ height: `${Math.max((d.value / top) * 100, d.value > 0 ? 2 : 0)}%` }}
                    />
                  </div>
                  <span className="h-6 pt-1 text-center text-[11px] leading-5 text-ink-3" aria-hidden="true">
                    {i % labelEvery === 0 ? d.label : ""}
                  </span>
                  <span
                    role="presentation"
                    className="pointer-events-none absolute bottom-full left-1/2 z-10 mb-1 -translate-x-1/2 whitespace-nowrap rounded-md border border-line bg-surface px-2 py-1 text-caption text-ink opacity-0 shadow-e2 group-hover:opacity-100 group-focus-visible:opacity-100"
                  >
                    {d.full ?? d.label}: <strong className="tabular-nums">{d.value}</strong>
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
      <TableView title={title} data={data} unit={unit} />
    </figure>
  );
}

/** Horizontal bars: label, track with the value drawn as a thin bar, direct value label. */
export function BarList({ title, data, unit = "Count", format = (n: number) => String(n) }: { title: string; data: Point[]; unit?: string; format?: (n: number) => string }) {
  const max = Math.max(1, ...data.map((d) => d.value));
  return (
    <figure aria-label={title} className="m-0">
      {data.length === 0 || data.every((d) => d.value === 0) ? (
        <p className="py-8 text-center text-sm text-ink-3">Nothing to show yet.</p>
      ) : (
        <ul className="space-y-2.5">
          {data.map((d) => (
            <li key={d.label} className="group grid grid-cols-[minmax(0,9rem)_1fr_auto] items-center gap-3 text-sm sm:grid-cols-[minmax(0,12rem)_1fr_auto]" title={`${d.full ?? d.label}: ${format(d.value)}`}>
              <span className="truncate text-ink-2">{d.label}</span>
              <span className="h-2.5 rounded-r-[4px] bg-slate-100" aria-hidden="true">
                <span
                  className={cn("block h-full rounded-r-[4px] bg-brand-700 transition-colors group-hover:bg-brand-900")}
                  style={{ width: `${(d.value / max) * 100}%` }}
                />
              </span>
              <span className="min-w-[2ch] text-right font-semibold tabular-nums text-ink">{format(d.value)}</span>
            </li>
          ))}
        </ul>
      )}
      <TableView title={title} data={data} unit={unit} />
    </figure>
  );
}

export function ChartCard({ title, description, children }: { title: string; description?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-xl border border-line bg-surface p-5">
      <h2 className="text-heading text-ink">{title}</h2>
      {description && <p className="mt-0.5 text-sm text-ink-3">{description}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}
