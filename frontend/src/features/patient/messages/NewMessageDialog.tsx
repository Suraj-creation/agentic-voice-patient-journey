import { useEffect, useMemo, useState } from "react";

import { api } from "@/api/client";
import { Field } from "@/components/common/Field";
import { ErrorAlert } from "@/components/common/FeedbackStates";
import { Modal } from "@/components/common/Modal";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { CONSULT_MODE_LABEL, QUEUE_LABEL, QUEUES, localToIso } from "@/lib/care";
import { errorText, useLoad } from "@/lib/useLoad";
import type { CareQueue, CareTaskKind, CareTaskPatientRead, ConsultMode, DoctorRead } from "@/types/api";

export interface MessagePreset {
  team?: CareQueue;
  kind?: CareTaskKind;
  subject?: string;
  message?: string;
  /** Preselect the doctor whose full name matches (results are ordered by a named doctor). */
  doctorName?: string | null;
  lockTeam?: boolean;
}

const KIND_OPTIONS: Record<CareQueue, Array<{ kind: CareTaskKind; label: string }>> = {
  doctor: [
    { kind: "question", label: "Ask a question" },
    { kind: "consult", label: "Request a consultation" },
    { kind: "callback", label: "Ask for a callback" },
  ],
  nursing: [{ kind: "question", label: "Ask a question" }],
  pharmacy: [{ kind: "question", label: "Ask a question" }],
  lab: [
    { kind: "question", label: "Ask a question" },
    { kind: "report_request", label: "Request a report" },
  ],
  billing: [{ kind: "billing_query", label: "Ask about a bill" }],
  front_desk: [{ kind: "question", label: "Ask a question" }],
};

const DEFAULT_MODES = ["in_person", "video", "phone"];

export function NewMessageDialog({
  open,
  onClose,
  onCreated,
  preset,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (task: CareTaskPatientRead) => void;
  preset?: MessagePreset;
}) {
  return (
    <Modal open={open} onClose={onClose} title="New message" description="Send a message to your care team. Replies appear in Messages.">
      <NewMessageForm onClose={onClose} onCreated={onCreated} preset={preset} />
    </Modal>
  );
}

function NewMessageForm({
  onClose,
  onCreated,
  preset,
}: {
  onClose: () => void;
  onCreated: (task: CareTaskPatientRead) => void;
  preset?: MessagePreset;
}) {
  const [team, setTeam] = useState<CareQueue>(preset?.team ?? "doctor");
  const [kind, setKind] = useState<CareTaskKind>(preset?.kind ?? KIND_OPTIONS[preset?.team ?? "doctor"][0].kind);
  const [doctorId, setDoctorId] = useState("");
  const [mode, setMode] = useState<ConsultMode | "">("");
  const [when, setWhen] = useState("");
  const [subject, setSubject] = useState(preset?.subject ?? "");
  const [message, setMessage] = useState(preset?.message ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const doctors = useLoad<DoctorRead[]>(() => api.doctors.list(), [], "Could not load doctors.");
  const activeDoctors = useMemo(() => (doctors.data ?? []).filter((d) => d.is_active), [doctors.data]);

  useEffect(() => {
    if (doctorId || activeDoctors.length === 0 || !preset?.doctorName) return;
    const match = activeDoctors.find((d) => d.full_name === preset.doctorName);
    if (match) setDoctorId(match.id);
  }, [activeDoctors, doctorId, preset?.doctorName]);

  const doctor = activeDoctors.find((d) => d.id === doctorId);
  const modes = (doctor?.consultation_modes?.length ? doctor.consultation_modes : DEFAULT_MODES) as ConsultMode[];
  const kinds = KIND_OPTIONS[team];
  const isConsult = team === "doctor" && kind === "consult";

  const changeTeam = (next: CareQueue) => {
    setTeam(next);
    setKind(KIND_OPTIONS[next][0].kind);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (team === "doctor" && !doctorId) return setError("Choose a doctor.");
    if (isConsult && !mode) return setError("Choose how you want to consult.");
    setBusy(true);
    try {
      const created = (await api.care.createTask({
        queue: team,
        kind,
        subject: subject.trim(),
        message: message.trim(),
        assigned_doctor_id: team === "doctor" ? doctorId : null,
        consult_mode: isConsult ? (mode as ConsultMode) : null,
        preferred_time: isConsult || kind === "callback" ? localToIso(when) : null,
      })) as CareTaskPatientRead;
      onCreated(created);
    } catch (err) {
      setError(errorText(err, "Could not send your message."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <Field id="nm-team" label="Who should receive it?" required>
        <Select value={team} disabled={preset?.lockTeam} onChange={(e) => changeTeam(e.target.value as CareQueue)}>
          {QUEUES.map((q) => (
            <option key={q} value={q}>
              {QUEUE_LABEL[q]}
            </option>
          ))}
        </Select>
      </Field>
      {team === "doctor" && (
        <Field id="nm-doctor" label="Doctor" required error={doctors.error}>
          <Select value={doctorId} onChange={(e) => setDoctorId(e.target.value)}>
            <option value="">{doctors.loading ? "Loading doctors..." : "Select a doctor"}</option>
            {activeDoctors.map((d) => (
              <option key={d.id} value={d.id}>
                {d.full_name} ({d.specialisation})
              </option>
            ))}
          </Select>
        </Field>
      )}
      {kinds.length > 1 && (
        <Field id="nm-kind" label="Type" required>
          <Select value={kind} onChange={(e) => setKind(e.target.value as CareTaskKind)}>
            {kinds.map((k) => (
              <option key={k.kind} value={k.kind}>
                {k.label}
              </option>
            ))}
          </Select>
        </Field>
      )}
      {isConsult && (
        <Field id="nm-mode" label="Consultation mode" required hint={doctor ? undefined : "Choose a doctor first to see the modes they offer."}>
          <Select value={mode} onChange={(e) => setMode(e.target.value as ConsultMode)} disabled={!doctor}>
            <option value="">Select a mode</option>
            {modes.map((m) => (
              <option key={m} value={m}>
                {CONSULT_MODE_LABEL[m] ?? m}
              </option>
            ))}
          </Select>
        </Field>
      )}
      {(isConsult || kind === "callback") && (
        <Field id="nm-when" label="Preferred time (optional)" hint="Hospital time (IST). The team confirms the final time.">
          <Input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} />
        </Field>
      )}
      <Field id="nm-subject" label="Subject" required>
        <Input value={subject} onChange={(e) => setSubject(e.target.value)} required minLength={2} maxLength={200} />
      </Field>
      <Field id="nm-body" label="Message" required hint="For an emergency, call the hospital emergency line instead.">
        <Textarea value={message} onChange={(e) => setMessage(e.target.value)} required maxLength={4000} rows={4} />
      </Field>
      <ErrorAlert message={error} />
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onClose} disabled={busy}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy || !subject.trim() || !message.trim()}>
          {busy ? "Sending..." : "Send message"}
        </Button>
      </div>
    </form>
  );
}
