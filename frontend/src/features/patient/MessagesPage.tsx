import { ArrowLeft, MessageSquarePlus, Send, Video } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api } from "@/api/client";
import { EmptyState, ErrorAlert, ListSkeleton } from "@/components/common/FeedbackStates";
import { ConfirmDialog } from "@/components/common/Modal";
import { PageHeader } from "@/components/common/PageHeader";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { NewMessageDialog } from "@/features/patient/messages/NewMessageDialog";
import { CONSULT_MODE_LABEL, KIND_LABEL, QUEUE_ICON, QUEUE_LABEL, ageOf, isHttpUrl } from "@/lib/care";
import { formatHospitalDateTime, formatHospitalDateTimeShort } from "@/lib/hospitalTime";
import { errorText, useLoad } from "@/lib/useLoad";
import { cn } from "@/lib/utils";
import type { CareTaskPatientRead } from "@/types/api";

const CLOSED = ["resolved", "declined", "cancelled"];

function Thread({
  task,
  onChange,
  onBack,
}: {
  task: CareTaskPatientRead;
  onChange: (t: CareTaskPatientRead) => void;
  onBack: () => void;
}) {
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const closed = CLOSED.includes(task.status);
  const Icon = QUEUE_ICON[task.queue];

  // Opening a thread marks the care team's messages as read.
  const needsRead = task.unread_count > 0;
  useEffect(() => {
    if (!needsRead) return;
    api.care
      .markRead(task.id)
      .then(() => onChange({ ...task, unread_count: 0 }))
      .catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [task.id, needsRead]);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [task.messages.length, task.id]);

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reply.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await api.care.patientReply(task.id, reply.trim());
      onChange(updated);
      setReply("");
    } catch (err) {
      setError(errorText(err, "Could not send your reply."));
    } finally {
      setBusy(false);
    }
  };

  const cancel = async () => {
    setBusy(true);
    setError(null);
    try {
      onChange(await api.care.cancel(task.id));
      setConfirmCancel(false);
    } catch (err) {
      setError(errorText(err, "Could not cancel this request."));
    } finally {
      setBusy(false);
    }
  };

  const isConsult = task.kind === "consult";

  return (
    <section aria-label="Conversation" className="flex min-h-[28rem] flex-col rounded-xl border border-line bg-surface">
      <div className="flex items-start gap-3 border-b border-line px-4 py-3">
        <button
          type="button"
          onClick={onBack}
          aria-label="Back to messages"
          className="-ml-1 mt-0.5 flex h-9 w-9 shrink-0 cursor-pointer items-center justify-center rounded-md text-ink-2 hover:bg-brand-50 lg:hidden"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
        </button>
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-heading text-ink">{task.subject}</h2>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-caption text-ink-3">
            <Icon className="h-3.5 w-3.5" aria-hidden="true" />
            {QUEUE_LABEL[task.queue]}
            {task.assigned_doctor_name ? ` · ${task.assigned_doctor_name}` : ""} · {KIND_LABEL[task.kind]}
          </p>
        </div>
        <StatusBadge status={task.status} />
      </div>

      {isConsult && (
        <div className="space-y-2 border-b border-line bg-surface-2 px-4 py-3 text-sm">
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-ink-2">
            {task.consult_mode && <span>Mode: {CONSULT_MODE_LABEL[task.consult_mode]}</span>}
            {task.preferred_time && <span>You asked for: {formatHospitalDateTime(task.preferred_time)}</span>}
            {task.scheduled_at && <span className="font-medium text-ink">Scheduled: {formatHospitalDateTime(task.scheduled_at)}</span>}
          </div>
          {task.meeting_url && isHttpUrl(task.meeting_url) ? (
            <a
              href={task.meeting_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex h-9 items-center gap-2 rounded-md bg-primary px-3 text-[13px] font-semibold text-primary-foreground hover:bg-brand-800"
            >
              <Video className="h-4 w-4" aria-hidden="true" />
              Join video consult
            </a>
          ) : (
            !closed && !task.scheduled_at && <p className="text-ink-3">Doctor will share a time.</p>
          )}
        </div>
      )}

      <ol className="flex-1 space-y-3 overflow-y-auto px-4 py-4" aria-label="Messages">
        {task.messages.map((m) => {
          const mine = m.author_role === "patient";
          return (
            <li key={m.id} className={cn("flex", mine ? "justify-end" : "justify-start")}>
              <div
                className={cn(
                  "max-w-[85%] rounded-xl px-3.5 py-2.5 text-sm",
                  mine ? "bg-brand-700 text-white" : "border border-line bg-surface-2 text-ink"
                )}
              >
                <div className={cn("mb-0.5 text-caption", mine ? "text-brand-100" : "text-ink-3")}>
                  {mine ? "You" : (m.author_name ?? "Care team")} · {formatHospitalDateTimeShort(m.created_at)}
                </div>
                <p className="whitespace-pre-wrap break-words">{m.body}</p>
              </div>
            </li>
          );
        })}
        <div ref={endRef} />
      </ol>

      <div className="space-y-3 border-t border-line px-4 py-3">
        <ErrorAlert message={error} />
        {closed ? (
          <p className="text-sm text-ink-3">This request is closed. Start a new message if you need more help.</p>
        ) : (
          <form onSubmit={send} className="space-y-2">
            <label htmlFor="reply-body" className="sr-only">
              Your reply
            </label>
            <Textarea
              id="reply-body"
              value={reply}
              onChange={(e) => setReply(e.target.value)}
              placeholder="Write a reply"
              rows={2}
              maxLength={4000}
            />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Button variant="ghost" size="sm" onClick={() => setConfirmCancel(true)} disabled={busy}>
                Cancel this request
              </Button>
              <Button type="submit" size="sm" disabled={busy || !reply.trim()} className="gap-1.5">
                <Send className="h-3.5 w-3.5" aria-hidden="true" />
                Send reply
              </Button>
            </div>
          </form>
        )}
      </div>

      <ConfirmDialog
        open={confirmCancel}
        title="Cancel this request?"
        description="The care team will see that you no longer need this."
        confirmLabel="Cancel request"
        destructive
        busy={busy}
        error={error}
        onConfirm={() => void cancel()}
        onClose={() => setConfirmCancel(false)}
      />
    </section>
  );
}

export function MessagesPage() {
  const [params, setParams] = useSearchParams();
  const selectedId = params.get("task");
  const { data, setData, loading, error, reload } = useLoad(() => api.care.myTasks(), [], "Could not load your messages.");
  const [composeOpen, setComposeOpen] = useState(false);

  const tasks = useMemo(
    () => [...(data ?? [])].sort((a, b) => b.updated_at.localeCompare(a.updated_at)),
    [data]
  );
  const selected = tasks.find((t) => t.id === selectedId) ?? null;

  const replace = (t: CareTaskPatientRead) =>
    setData((prev) => (prev ?? []).map((x) => (x.id === t.id ? t : x)));
  const select = (id: string | null) => setParams(id ? { task: id } : {}, { replace: false });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Messages"
        description="Conversations with your doctors, nurses, pharmacy, lab and billing teams."
        actions={
          <Button onClick={() => setComposeOpen(true)} className="gap-2">
            <MessageSquarePlus className="h-4 w-4" aria-hidden="true" />
            New message
          </Button>
        }
      />
      <ErrorAlert message={error} />
      {loading && !data ? (
        <ListSkeleton rows={4} label="Loading messages" />
      ) : tasks.length === 0 && !error ? (
        <EmptyState
          title="No messages yet"
          description="Ask your care team a question, request a consultation or ask for a callback."
          action={<Button onClick={() => setComposeOpen(true)}>Write a message</Button>}
        />
      ) : (
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[22rem_minmax(0,1fr)]">
          <ul className={cn("space-y-2", selected && "hidden lg:block")} aria-label="Conversations">
            {tasks.map((t) => {
              const Icon = QUEUE_ICON[t.queue];
              const active = t.id === selectedId;
              return (
                <li key={t.id}>
                  <button
                    type="button"
                    onClick={() => select(t.id)}
                    aria-current={active ? "true" : undefined}
                    className={cn(
                      "flex w-full cursor-pointer items-start gap-3 rounded-xl border px-3.5 py-3 text-left transition-colors hover:bg-brand-50",
                      active ? "border-brand-600 bg-brand-50" : "border-line bg-surface"
                    )}
                  >
                    <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-100 text-brand-800">
                      <Icon className="h-4 w-4" aria-hidden="true" />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-2">
                        <span className="truncate text-sm font-semibold text-ink">{t.subject}</span>
                        {t.unread_count > 0 && (
                          <span
                            className="h-2 w-2 shrink-0 rounded-full bg-brand-700"
                            role="img"
                            aria-label={`${t.unread_count} unread`}
                          />
                        )}
                      </span>
                      <span className="mt-0.5 block truncate text-caption text-ink-3">
                        {QUEUE_LABEL[t.queue]}
                        {t.assigned_doctor_name ? ` · ${t.assigned_doctor_name}` : ""} · {ageOf(t.updated_at)} ago
                      </span>
                      <span className="mt-1.5 block">
                        <StatusBadge status={t.status} />
                      </span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
          <div className={cn(!selected && "hidden lg:block")}>
            {selected ? (
              <Thread key={selected.id} task={selected} onChange={replace} onBack={() => select(null)} />
            ) : (
              <EmptyState title="Select a conversation" description="Pick a message on the left to read it and reply." />
            )}
          </div>
        </div>
      )}
      <NewMessageDialog
        open={composeOpen}
        onClose={() => setComposeOpen(false)}
        onCreated={(t) => {
          setComposeOpen(false);
          void reload().then(() => select(t.id));
        }}
      />
    </div>
  );
}
