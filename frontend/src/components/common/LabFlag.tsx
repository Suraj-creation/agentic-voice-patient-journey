import { ArrowDown, ArrowUp, Check, TriangleAlert } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { humanize } from "@/lib/format";

export type FlagTone = "normal" | "high" | "low" | "critical" | "unknown";

export function flagTone(flag: string | null | undefined): FlagTone {
  const f = (flag ?? "").trim().toLowerCase();
  if (!f) return "unknown";
  if (["normal", "n", "within range"].includes(f)) return "normal";
  if (["high", "h", "above"].includes(f)) return "high";
  if (["low", "l", "below"].includes(f)) return "low";
  if (f.includes("crit") || f === "c" || f.includes("abnormal") || f === "hh" || f === "ll") return "critical";
  return "unknown";
}

/** Flag as colour + icon + the lab's own word; never a diagnosis. */
export function LabFlag({ flag }: { flag: string | null | undefined }) {
  const tone = flagTone(flag);
  if (tone === "unknown" && !flag) return <span className="text-ink-3">-</span>;
  const label = humanize(flag);
  const props =
    tone === "normal"
      ? { variant: "success" as const, Icon: Check }
      : tone === "high"
        ? { variant: "warning" as const, Icon: ArrowUp }
        : tone === "low"
          ? { variant: "info" as const, Icon: ArrowDown }
          : tone === "critical"
            ? { variant: "destructive" as const, Icon: TriangleAlert }
            : { variant: "secondary" as const, Icon: null };
  return (
    <Badge variant={props.variant} data-flag={tone} className="whitespace-nowrap">
      {props.Icon && <props.Icon className="h-3 w-3" aria-hidden="true" />}
      {label}
    </Badge>
  );
}

export function ResultsTable({ results }: { results: Array<{ id: string; analyte: string; value: string; unit: string | null; reference_range: string | null; flag: string | null }> }) {
  return (
    <>
      <thead>
        <tr>
          <th scope="col">Test</th>
          <th scope="col" className="num">Result</th>
          <th scope="col">Unit</th>
          <th scope="col">Reference range</th>
          <th scope="col">Flag</th>
        </tr>
      </thead>
      <tbody>
        {results.map((r) => (
          <tr key={r.id}>
            <th scope="row" className="font-medium">{r.analyte}</th>
            <td className="num font-semibold tabular-nums">{r.value}</td>
            <td>{r.unit ?? "-"}</td>
            <td>{r.reference_range ?? "-"}</td>
            <td>
              <LabFlag flag={r.flag} />
            </td>
          </tr>
        ))}
      </tbody>
    </>
  );
}
