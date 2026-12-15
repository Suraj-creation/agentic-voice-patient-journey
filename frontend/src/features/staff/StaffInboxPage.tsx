import { Inbox, MessageSquarePlus, RefreshCw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api } from "@/api/client";
import { EmptyState, ErrorAlert, ListSkeleton } from "@/components/common/FeedbackStates";
import { PageHeader } from "@/components/common/PageHeader";
import type { PickedPatient } from "@/components/common/PatientPicker";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { useAuth } from "@/context/AuthContext";
import { NewOutboundDialog } from "@/features/staff/inbox/NewOutboundDialog";
import { ThreadPanel } from "@/features/staff/inbox/ThreadPanel";
import { KIND_LABEL, QUEUES, QUEUE_ICON, QUEUE_LABEL, ROLE_QUEUES, ageOf } from "@/lib/care";
import { humanize } from "@/lib/format";
import { useLoad } from "@/lib/useLoad";
import { cn } from "@/lib/utils";
import type { CareQueue, CareTaskStaffRead, CareTaskStatus } from "@/types/api";

const STATUSES: CareTaskStatus[] = ["open", "escalated", "in_progress", "waiting_patient", "scheduled", "resolved", "declined", "cancelled"];
const POLL_MS = 30_000;

export function StaffInboxPage() {
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const selectedId = params.get("task");
  const myQueues = (user && ROLE_QUEUES[user.role]) || QUEUES;
  const [queue, setQueue] = useState<CareQueue | "">("");
  const [status, setStatus] = useState<CareTaskStatus | "">("");
  const [composeOpen, setComposeOpen] = useState(false);

  const { data, setData, loading, error, reload } = useLoad(
    () => api.care.inbox({ queue: queue || undefined, status: status || undefined, limit: 200 }),
    [queue, status],
    "Could not load the inbox."
  );

  useEffect(() => {
    const t = setInterval(() => void reload(), POLL_MS);
    return () => clearInterval(t);
  }, [reload]);

  const tasks = useMemo(() => {
    const rank = (t: CareTaskStaffRead) => (t.status === "escalated" ? 0 : t.priority === "urgent" ? 1 : 2);
    return [...(data ?? [])].sort((a, b) => rank(a) - rank(b) || b.updated_at.localeCompare(a.updated_at));
  }, [data]);
  const selected = tasks.find((t) => t.id === selectedId) ?? null;

  const known: PickedPatient[] = useMemo(() => {
    const m = new Map<string, PickedPatient>();
    for (const t of data ?? []) m.set(t.patient_id, { id: t.patient_id, name: t.patient_name, code: t.patient_code });
    return [...m.values()];
  }, [data]);

  const replace = (t: CareTaskStaffRead) => setData((prev) => (prev ?? []).map((x) => (x.id === t.id ? t : x)));
  const select = (id: string | null) => setParams(id ? { task: id } : {});
  const canOpenPatient = user?.role !== "pharmacist" && user?.role !== "lab_technician" && user?.role !== "billing";
  const showTabs = myQueues.length > 1;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Care inbox"
        description={
          user?.role === "admin"
            ? "Every care team queue."
            : `Requests for ${myQueues.map((q) => QUEUE_LABEL[q]).join(", ")}${user?.role === "receptionist" ? " and any escalated request" : ""}.`
        }
        actions={
          <>
            <Button variant="outline" size="sm" className="gap-1.5" onClick={() => void reload()} disabled={loading}>
              <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} aria-hidden="true" />
              Refresh
            </Button>
            <Button size="sm" className="gap-1.5" onClick={() => setComposeOpen(true)}>
              <MessageSquarePlus className="h-4 w-4" aria-hidden="true" />
              New outbound message
            </Button>
          </>
        }
      />

      <div className="flex flex-wrap items-center gap-3">
        {showTabs && (
          <div role="tablist" aria-label="Queues" className="flex flex-wrap gap-1.5">
            {(["", ...myQueues] as Array<CareQueue | "">).map((q) => (
              <button
                key={q || "all"}
                role="tab"
                type="button"
                aria-selected={queue === q}
                onClick={() => setQueue(q)}
                className={cn(
                  "h-9 cursor-pointer rounded-full border px-3.5 text-[13px] font-semibold transition-colors",
                  queue === q ? "border-brand-700 bg-brand-700 text-white" : "border-line-strong bg-surface text-ink-2 hover:bg-brand-50"
                )}
              >
                {q ? QUEUE_LABEL[q] : "All queues"}
              </button>
            ))}
          </div>
        )}
        <label className="ml-auto flex items-center gap-2 text-sm text-ink-2">
          Status
          <Select aria-label="Status filter" className="h-9 w-auto" value={status} onChange={(e) => setStatus(e.target.value as CareTaskStatus | "")}>
            <option value="">All statuses</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {humanize(s)}
              </option>
            ))}
          </Select>
        </label>
      </div>

      <ErrorAlert message={error} />
      {loading && !data ? (
        <ListSkeleton rows={5} label="Loading inbox" />
      ) : tasks.length === 0 && !error ? (
        <EmptyState icon={Inbox} title="Nothing waiting" description="No requests match these filters. New patient messages appear here." />
      ) : (
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[24rem_minmax(0,1fr)]">
          <ul className={cn("max-h-[70vh] space-y-2 overflow-y-auto", selected && "hidden lg:block")} aria-label="Requests">
            {tasks.map((t) => {
              const Icon = QUEUE_ICON[t.queue];
              const active = t.id === selectedId;
              const escalated = t.status === "escalated";
              return (
                <li key={t.id}>
                  <button
                    type="button"
                    onClick={() => select(t.id)}
                    aria-current={active ? "true" : undefined}
                    data-escalated={escalated || undefined}
                    className={cn(
                      "w-full cursor-pointer rounded-xl border px-3.5 py-3 text-left transition-colors",
                      escalated ? "border-danger-line border-l-4 border-l-danger bg-danger-soft hover:bg-danger-soft" : "hover:bg-brand-50",
                      active ? "border-brand-600 bg-brand-50" : !escalated && "border-line bg-surface"
                    )}
                  >
                    <span className="flex items-start justify-between gap-2">
                      <span className="min-w-0 truncate text-sm font-semibold text-ink">{t.patient_name}</span>
                      <span className="shrink-0 text-caption text-ink-3">{ageOf(t.created_at)}</span>
                    </span>
                    <span className="mt-0.5 block truncate text-sm text-ink-2">{t.subject}</span>
                    <span className="mt-2 flex flex-wrap items-center gap-1.5">
                      <StatusBadge status={t.status} />
                      {t.priority !== "routine" && <StatusBadge status={t.priority} />}
                      <span className="inline-flex items-center gap-1 text-caption text-ink-3">
                        <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                        {QUEUE_LABEL[t.queue]} · {KIND_LABEL[t.kind]}
                      </span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
          <div className={cn(!selected && "hidden lg:block")}>
            {selected ? (
              <ThreadPanel key={selected.id} task={selected} onUpdated={replace} onBack={() => select(null)} canOpenPatient={canOpenPatient} />
            ) : (
              <EmptyState title="Select a request" description="Pick a request on the left to read the thread and reply." />
            )}
          </div>
        </div>
      )}
      <NewOutboundDialog
        open={composeOpen}
        onClose={() => setComposeOpen(false)}
        known={known}
        onCreated={(t) => {
          setComposeOpen(false);
          void reload().then(() => select(t.id));
        }}
      />
    </div>
  );
}
