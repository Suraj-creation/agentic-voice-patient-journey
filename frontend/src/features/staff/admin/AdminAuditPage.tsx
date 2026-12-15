import { ScrollText } from "lucide-react";
import { useState } from "react";

import { api } from "@/api/client";
import { DataTable } from "@/components/common/DataTable";
import { EmptyState, ErrorAlert, ListSkeleton } from "@/components/common/FeedbackStates";
import { Field } from "@/components/common/Field";
import { PageHeader } from "@/components/common/PageHeader";
import { Input, Select } from "@/components/ui/input";
import { formatHospitalDateTimeShort } from "@/lib/hospitalTime";
import { useLoad } from "@/lib/useLoad";

export function AdminAuditPage() {
  const [entity, setEntity] = useState("");
  const [action, setAction] = useState("");
  const [limit, setLimit] = useState("100");
  const { data, loading, error } = useLoad(
    () => api.admin.audit({ limit: Number(limit), entity: entity.trim() || undefined, action: action.trim() || undefined }),
    [entity, action, limit],
    "Could not load the audit log."
  );
  const rows = data ?? [];
  return (
    <div className="space-y-5">
      <PageHeader title="Audit log" description="Every administrative change and consultation status change, newest first." />
      <div className="flex flex-wrap items-end gap-3">
        <Field id="aud-entity" label="Entity" hint="For example doctor, department, user">
          <Input value={entity} onChange={(e) => setEntity(e.target.value)} />
        </Field>
        <Field id="aud-action" label="Action" hint="For example update, create">
          <Input value={action} onChange={(e) => setAction(e.target.value)} />
        </Field>
        <Field id="aud-limit" label="Show">
          <Select value={limit} onChange={(e) => setLimit(e.target.value)}>
            {["50", "100", "250", "500"].map((n) => (
              <option key={n} value={n}>
                Latest {n}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <ErrorAlert message={error} />
      {loading && !data ? (
        <ListSkeleton rows={6} label="Loading audit log" />
      ) : rows.length === 0 && !error ? (
        <EmptyState icon={ScrollText} title="No entries" description="No audit entries match these filters." />
      ) : (
        <DataTable caption="Audit log">
          <thead>
            <tr>
              <th scope="col">When</th>
              <th scope="col">Who</th>
              <th scope="col">Action</th>
              <th scope="col">Entity</th>
              <th scope="col">Summary</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="whitespace-nowrap">{formatHospitalDateTimeShort(r.created_at)}</td>
                <td className="break-all">{r.actor_email ?? "system"}</td>
                <td className="font-mono text-xs">{r.action}</td>
                <td>
                  {r.entity}
                  {r.entity_id && <div className="max-w-[10rem] truncate font-mono text-[11px] text-ink-3" title={r.entity_id}>{r.entity_id}</div>}
                </td>
                <td>{r.summary}</td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      )}
    </div>
  );
}
