import { Activity } from "lucide-react";
import { useState } from "react";

import { api } from "@/api/client";
import { DataTable } from "@/components/common/DataTable";
import { EmptyState, ErrorAlert, ListSkeleton } from "@/components/common/FeedbackStates";
import { Field } from "@/components/common/Field";
import { PageHeader } from "@/components/common/PageHeader";
import { StatGrid, StatTile } from "@/components/common/StatTile";
import { Badge } from "@/components/ui/badge";
import { Input, Select } from "@/components/ui/input";
import { formatHospitalDateTimeShort } from "@/lib/hospitalTime";
import { useLoad } from "@/lib/useLoad";

const OUTCOMES = ["answered", "partial", "no_evidence", "awaiting_confirmation", "executed", "safety", "error"];

export function AdminTracesPage() {
  const [intent, setIntent] = useState("");
  const [outcome, setOutcome] = useState("");
  const [failedOnly, setFailedOnly] = useState(false);
  const summary = useLoad(() => api.admin.tracesSummary(), [], "Could not load the trace summary.");
  const { data, loading, error } = useLoad(
    () => api.admin.traces({ limit: 100, intent: intent.trim() || undefined, outcome: outcome || undefined, failed_only: failedOnly }),
    [intent, outcome, failedOnly],
    "Could not load agent traces."
  );
  const rows = data ?? [];
  const s = summary.data;
  return (
    <div className="space-y-5">
      <PageHeader title="Agent traces" description="One row per assistant turn: intent, tools and outcome. Message text is never stored here." />
      <ErrorAlert message={summary.error} />
      {s && (
        <StatGrid className="lg:grid-cols-5">
          <StatTile label="Turns (24h)" value={s.turns} />
          <StatTile label="Voice share" value={`${Math.round(s.voice_share * 100)}%`} />
          <StatTile label="Avg latency" value={`${s.avg_latency_ms} ms`} />
          <StatTile label="p95 latency" value={`${s.p95_latency_ms} ms`} />
          <StatTile label="Tool failure rate" value={`${(s.tool_failure_rate * 100).toFixed(1)}%`} tone={s.tool_failure_rate > 0.05 ? "danger" : "default"} />
        </StatGrid>
      )}
      <div className="flex flex-wrap items-end gap-3">
        <Field id="trc-intent" label="Intent" hint="For example book_appointment">
          <Input value={intent} onChange={(e) => setIntent(e.target.value)} />
        </Field>
        <Field id="trc-outcome" label="Outcome">
          <Select value={outcome} onChange={(e) => setOutcome(e.target.value)}>
            <option value="">All</option>
            {OUTCOMES.map((o) => (
              <option key={o} value={o}>
                {o.replace("_", " ")}
              </option>
            ))}
          </Select>
        </Field>
        <label className="flex items-center gap-2 pb-2 text-sm text-ink-2">
          <input type="checkbox" checked={failedOnly} onChange={(e) => setFailedOnly(e.target.checked)} />
          Failures only
        </label>
      </div>
      <ErrorAlert message={error} />
      {loading && !data ? (
        <ListSkeleton rows={6} label="Loading agent traces" />
      ) : rows.length === 0 && !error ? (
        <EmptyState icon={Activity} title="No traces" description="No agent turns match these filters." />
      ) : (
        <DataTable caption="Agent turn traces">
          <thead>
            <tr>
              <th scope="col">When</th>
              <th scope="col">Patient</th>
              <th scope="col">Channel</th>
              <th scope="col">Language</th>
              <th scope="col">Intent</th>
              <th scope="col">Flow</th>
              <th scope="col">Tools</th>
              <th scope="col">Latency</th>
              <th scope="col">Outcome</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="whitespace-nowrap">{formatHospitalDateTimeShort(r.created_at)}</td>
                <td>
                  {r.patient_name ?? "Unknown"}
                  {r.patient_code && <div className="font-mono text-[11px] text-ink-3">{r.patient_code}</div>}
                </td>
                <td>{r.channel}</td>
                <td className="uppercase">{r.language ?? "-"}</td>
                <td className="font-mono text-xs">{r.intent ?? "-"}</td>
                <td className="text-xs">{r.flow_type ? `${r.flow_type}${r.flow_step ? ` / ${r.flow_step}` : ""}` : "-"}</td>
                <td>
                  <div className="flex flex-wrap gap-1">
                    {r.tools.length === 0 && "-"}
                    {r.tools.map((t, i) => (
                      <Badge key={`${t.tool}-${i}`} variant={t.success ? "secondary" : "destructive"} title={t.error_code ?? undefined}>
                        {t.section != null && "Part " + t.section + " · "}{t.tool}
                        {t.source_count != null && " · " + t.source_count + " sources"}
                        {t.top_similarity != null && " · score " + t.top_similarity.toFixed(2)}
                        {t.elapsed_ms != null && " · " + t.elapsed_ms + " ms"}
                      </Badge>
                    ))}
                  </div>
                </td>
                <td className="whitespace-nowrap">{r.latency_ms} ms</td>
                <td>
                  <Badge variant={r.outcome === "error" ? "destructive" : r.outcome === "safety" ? "warning" : "outline"}>{r.outcome.replace("_", " ")}</Badge>
                </td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      )}
    </div>
  );
}
