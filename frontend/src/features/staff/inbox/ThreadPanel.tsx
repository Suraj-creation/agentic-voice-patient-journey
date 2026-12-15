import { ArrowLeft, Eye, Lock, Send, Video } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "@/api/client";
import { Field } from "@/components/common/Field";
import { ErrorAlert } from "@/components/common/FeedbackStates";
import { ConfirmDialog, Modal } from "@/components/common/Modal";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/context/AuthContext";
import { CONSULT_MODE_LABEL, KIND_LABEL, QUEUE_LABEL, isHttpUrl, localToIso } from "@/lib/care";
import { formatHospitalDateTime, formatHospitalDateTimeShort } from "@/lib/hospitalTime";
import { errorText } from "@/lib/useLoad";
import { cn } from "@/lib/utils";
import type { CareTaskPriority, CareTaskStaffRead, CareTaskStatus, MessageVisibility } from "@/types/api";

const CLOSED: CareTaskStatus[] = ["resolved", "declined", "cancelled"];

/** Full thread for staff: internal notes are visibly different and labelled. */
export function MessageList({ task }: { task: CareTaskStaffRead }) {
  return (
    <ol className="space-y-3" aria-label="Thread">
      {task.messages.map((m) => {
        const internal = m.visibility === "internal";
        const fromPatient = m.author_role === "patient";
        return (
          <li
            key={m.id}
            data-visibility={m.visibility}
            className={cn(
              "rounded-lg border px-3.5 py-2.5 text-sm",
              internal
                ? "border-dashed border-warning bg-warning-soft text-warning-ink"
                : fromPatient
                  ? "border-line bg-surface text-ink"
                  : "border-brand-200 bg-brand-50 text-ink"
            )}
          >
            <div className="mb-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-caption">
              <span className="font-semibold">{fromPatient ? task.patient_name : (m.author_name ?? m.author_role)}</span>
              <span className={internal ? "text-warning-ink" : "text-ink-3"}>
                {fromPatient ? "Patient" : m.author_role.replace(/_/g, " ")} · {formatHospitalDateTimeShort(m.created_at)}
              </span>
              {internal ? (
                <span className="inline-flex items-center gap-1 rounded-full bg-warning px-2 py-0.5 font-semibold text-white">
                  <Lock className="h-3 w-3" aria-hidden="true" />
                  Internal note, not visible to patient
                </span>
              ) : (
                !fromPatient && (
                  <span className="inline-flex items-center gap-1 text-ink-3">
                    <Eye className="h-3 w-3" aria-hidden="true" />
                    Visible to patient
                  </span>
                )
              )}
            </div>
            <p className="whitespace-pre-wrap break-words">{m.body}</p>
          </li>
        );
      })}
    </ol>
  );
}

export function Composer({ task, onUpdated }: { task: CareTaskStaffRead; onUpdated: (t: CareTaskStaffRead) => void }) {
  const [visibility, setVisibility] = useState<MessageVisibility>("patient");
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const internal = visibility === "internal";

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!body.trim()) return;
    setBusy(true);
    setError(null);
    try {
      onUpdated(await api.care.staffReply(task.id, body.trim(), visibility));
      setBody("");
    } catch (err) {
      setError(errorText(err, "Could not send the message."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      onSubmit={submit}
      className={cn("space-y-2 rounded-lg border p-3", internal ? "border-dashed border-warning bg-warning-soft" : "border-line bg-surface")}
    >
      <fieldset>
        <legend className="mb-1.5 text-caption font-semibold text-ink-2">Who can read this reply?</legend>
        <div role="radiogroup" aria-label="Message visibility" className="inline-flex overflow-hidden rounded-md border border-line-strong">
          {(
            [
              ["patient", "Patient-visible", Eye],
              ["internal", "Internal note", Lock],
            ] as const
          ).map(([value, label, Icon]) => (
            <label
              key={value}
              className={cn(
                "inline-flex h-9 cursor-pointer items-center gap-1.5 px-3 text-[13px] font-semibold has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-brand-700",
                visibility === value
                  ? value === "internal"
                    ? "bg-warning text-white"
                    : "bg-primary text-primary-foreground"
                  : "bg-surface text-ink-2 hover:bg-brand-50"
              )}
            >
              <input
                type="radio"
                name={`vis-${task.id}`}
                value={value}
                checked={visibility === value}
                onChange={() => setVisibility(value)}
                className="sr-only"
              />
              <Icon className="h-3.5 w-3.5" aria-hidden="true" />
              {label}
            </label>
          ))}
        </div>
      </fieldset>
      <p className={cn("text-caption", internal ? "text-warning-ink" : "text-ink-3")}>
        {internal
          ? "Only staff can see this note. The patient will not."
          : `The patient will see this message and be notified.`}
      </p>
      <label htmlFor={`reply-${task.id}`} className="sr-only">
        Message
      </label>
      <Textarea id={`reply-${task.id}`} value={body} onChange={(e) => setBody(e.target.value)} rows={3} maxLength={4000} placeholder={internal ? "Write an internal note" : "Write a reply to the patient"} />
      <ErrorAlert message={error} />
      <div className="flex justify-end">
        <Button type="submit" size="sm" disabled={busy || !body.trim()} variant={internal ? "warm" : "default"} className="gap-1.5">
          <Send className="h-3.5 w-3.5" aria-hidden="true" />
          {internal ? "Save internal note" : "Send to patient"}
        </Button>
      </div>
    </form>
  );
}

export function ThreadPanel({
  task,
  onUpdated,
  onBack,
  canOpenPatient,
}: {
  task: CareTaskStaffRead;
  onUpdated: (t: CareTaskStaffRead) => void;
  onBack: () => void;
  canOpenPatient: boolean;
}) {
  const { user } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [scheduleOpen, setScheduleOpen] = useState(false);
  const [declineOpen, setDeclineOpen] = useState(false);
  const closed = CLOSED.includes(task.status);

  const patch = async (payload: Parameters<typeof api.care.update>[1]) => {
    setBusy(true);
    setError(null);
    try {
      onUpdated(await api.care.update(task.id, payload));
      return true;
    } catch (err) {
      setError(errorText(err, "Could not update this request."));
      return false;
    } finally {
      setBusy(false);
    }
  };

  const canAccept = task.status === "open" || task.status === "escalated" || task.status === "waiting_patient";

  return (
    <section aria-label="Request" className="flex flex-col rounded-xl border border-line bg-surface">
      <div className="flex items-start gap-3 border-b border-line px-4 py-3">
        <button
          type="button"
          onClick={onBack}
          aria-label="Back to inbox"
          className="-ml-1 mt-0.5 flex h-9 w-9 shrink-0 cursor-pointer items-center justify-center rounded-md text-ink-2 hover:bg-brand-50 lg:hidden"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
        </button>
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-heading text-ink">{task.subject}</h2>
          <p className="mt-0.5 text-caption text-ink-3">
            {canOpenPatient ? (
              <Link to={`/staff/patients/${task.patient_id}`} className="font-medium text-brand-800 hover:underline">
                {task.patient_name}
              </Link>
            ) : (
              <span className="font-medium text-ink-2">{task.patient_name}</span>
            )}{" "}
            · {task.patient_code} · {QUEUE_LABEL[task.queue]}
            {task.assigned_doctor_name ? ` · ${task.assigned_doctor_name}` : ""} · {KIND_LABEL[task.kind]}
          </p>
        </div>
        <StatusBadge status={task.status} />
      </div>

      <div className="space-y-2 border-b border-line bg-surface-2 px-4 py-3 text-sm">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <label className="flex items-center gap-2 text-ink-2">
            Priority
            <Select
              aria-label="Priority"
              className="h-8 w-auto py-0 text-[13px]"
              value={task.priority}
              disabled={busy || closed}
              onChange={(e) => void patch({ priority: e.target.value as CareTaskPriority })}
            >
              <option value="routine">Routine</option>
              <option value="soon">Soon</option>
              <option value="urgent">Urgent</option>
            </Select>
          </label>
          {task.consult_mode && <span className="text-ink-2">Mode: {CONSULT_MODE_LABEL[task.consult_mode]}</span>}
          {task.preferred_time && <span className="text-ink-2">Preferred: {formatHospitalDateTime(task.preferred_time)}</span>}
          {task.scheduled_at && <span className="font-medium text-ink">Scheduled: {formatHospitalDateTime(task.scheduled_at)}</span>}
        </div>
        {task.meeting_url && isHttpUrl(task.meeting_url) && (
          <a href={task.meeting_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1.5 text-brand-800 underline">
            <Video className="h-4 w-4" aria-hidden="true" />
            Video link
          </a>
        )}
      </div>

      <div className="max-h-[26rem] min-h-[8rem] overflow-y-auto px-4 py-4">
        <MessageList task={task} />
      </div>

      <div className="space-y-3 border-t border-line px-4 py-3">
        <ErrorAlert message={error} />
        {!closed && (
          <div className="flex flex-wrap gap-2" role="group" aria-label="Request actions">
            {canAccept && (
              <Button size="sm" variant="secondary" disabled={busy} onClick={() => void patch({ status: "in_progress", assigned_user_id: user?.id })}>
                Accept
              </Button>
            )}
            <Button size="sm" variant="outline" disabled={busy} onClick={() => setScheduleOpen(true)}>
              Schedule
            </Button>
            {task.status !== "waiting_patient" && (
              <Button size="sm" variant="outline" disabled={busy} onClick={() => void patch({ status: "waiting_patient" })}>
                Waiting for patient
              </Button>
            )}
            <Button size="sm" variant="outline" disabled={busy} onClick={() => void patch({ status: "resolved" })}>
              Resolve
            </Button>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => setDeclineOpen(true)}>
              Decline
            </Button>
          </div>
        )}
        {closed ? <p className="text-sm text-ink-3">This request is {task.status}. Start a new outbound message to reach the patient.</p> : <Composer task={task} onUpdated={onUpdated} />}
      </div>

      <ScheduleDialog
        open={scheduleOpen}
        onClose={() => setScheduleOpen(false)}
        onSave={async (iso, url) => {
          const ok = await patch({ status: "scheduled", scheduled_at: iso, ...(url ? { meeting_url: url } : {}) });
          if (ok) setScheduleOpen(false);
        }}
        busy={busy}
        error={error}
        mode={task.consult_mode}
        initialUrl={task.meeting_url}
      />
      <ConfirmDialog
        open={declineOpen}
        title="Decline this request?"
        description="The patient is notified that the request was declined. Add a patient-visible reply first if they need a reason."
        confirmLabel="Decline request"
        destructive
        busy={busy}
        onConfirm={async () => {
          if (await patch({ status: "declined" })) setDeclineOpen(false);
        }}
        onClose={() => setDeclineOpen(false)}
      />
    </section>
  );
}

export function ScheduleDialog({
  open,
  onClose,
  onSave,
  busy,
  error,
  mode,
  initialUrl,
}: {
  open: boolean;
  onClose: () => void;
  onSave: (iso: string, url: string | null) => void | Promise<void>;
  busy: boolean;
  error: string | null;
  mode: string | null;
  initialUrl: string | null;
}) {
  return (
    <Modal open={open} onClose={onClose} title="Schedule" description="Set the date and time. The patient is notified." size="sm">
      <ScheduleForm onClose={onClose} onSave={onSave} busy={busy} error={error} mode={mode} initialUrl={initialUrl} />
    </Modal>
  );
}

function ScheduleForm({
  onClose,
  onSave,
  busy,
  error,
  mode,
  initialUrl,
}: {
  onClose: () => void;
  onSave: (iso: string, url: string | null) => void | Promise<void>;
  busy: boolean;
  error: string | null;
  mode: string | null;
  initialUrl: string | null;
}) {
  const [when, setWhen] = useState("");
  const [url, setUrl] = useState(initialUrl ?? "");
  const [localError, setLocalError] = useState<string | null>(null);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const iso = localToIso(when);
    if (!iso) return setLocalError("Choose a date and time.");
    if (url.trim() && !isHttpUrl(url.trim())) return setLocalError("The video link must start with https://");
    setLocalError(null);
    void onSave(iso, url.trim() || null);
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <Field id="sched-when" label="Date and time (hospital time, IST)" required>
        <Input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} required />
      </Field>
      <Field id="sched-url" label="Video link (optional)" hint={mode === "video" ? "Paste the meeting link so the patient can join." : "Only needed for video consults."}>
        <Input type="url" inputMode="url" placeholder="https://" value={url} onChange={(e) => setUrl(e.target.value)} />
      </Field>
      <ErrorAlert message={localError ?? error} />
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onClose} disabled={busy}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy}>
          Save schedule
        </Button>
      </div>
    </form>
  );
}
