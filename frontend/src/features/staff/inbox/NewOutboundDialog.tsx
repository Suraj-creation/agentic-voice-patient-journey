import { useState } from "react";

import { api } from "@/api/client";
import { Field } from "@/components/common/Field";
import { ErrorAlert } from "@/components/common/FeedbackStates";
import { Modal } from "@/components/common/Modal";
import { PatientPicker, type PickedPatient } from "@/components/common/PatientPicker";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/context/AuthContext";
import { QUEUES, QUEUE_LABEL } from "@/lib/care";
import { errorText, useLoad } from "@/lib/useLoad";
import type { CareQueue, CareTaskStaffRead } from "@/types/api";

export function NewOutboundDialog({
  open,
  onClose,
  onCreated,
  known,
  initialPatient,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (t: CareTaskStaffRead) => void;
  known: PickedPatient[];
  initialPatient?: PickedPatient | null;
}) {
  return (
    <Modal open={open} onClose={onClose} title="New outbound message" description="Start a conversation with a patient. They are notified.">
      <Form onClose={onClose} onCreated={onCreated} known={known} initialPatient={initialPatient ?? null} />
    </Modal>
  );
}

function Form({
  onClose,
  onCreated,
  known,
  initialPatient,
}: {
  onClose: () => void;
  onCreated: (t: CareTaskStaffRead) => void;
  known: PickedPatient[];
  initialPatient: PickedPatient | null;
}) {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [patient, setPatient] = useState<PickedPatient | null>(initialPatient);
  const [queue, setQueue] = useState<CareQueue>("front_desk");
  const [doctorId, setDoctorId] = useState("");
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const doctors = useLoad(() => (isAdmin ? api.doctors.list() : Promise.resolve([])), [isAdmin]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!patient) return setError("Choose a patient.");
    if (isAdmin && queue === "doctor" && !doctorId) return setError("Choose the doctor this message comes from.");
    setBusy(true);
    setError(null);
    try {
      const t = (await api.care.createTask({
        patient_id: patient.id,
        kind: "outbound",
        queue: isAdmin ? queue : undefined,
        assigned_doctor_id: isAdmin && queue === "doctor" ? doctorId : undefined,
        subject: subject.trim(),
        message: message.trim(),
      })) as CareTaskStaffRead;
      onCreated(t);
    } catch (err) {
      setError(errorText(err, "Could not send the message."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <Field id="ob-patient" label="Patient" required>
        <div>
          <PatientPicker value={patient} onChange={setPatient} known={known} />
        </div>
      </Field>
      {isAdmin && (
        <Field id="ob-queue" label="Send from team" required>
          <Select value={queue} onChange={(e) => setQueue(e.target.value as CareQueue)}>
            {QUEUES.map((q) => (
              <option key={q} value={q}>
                {QUEUE_LABEL[q]}
              </option>
            ))}
          </Select>
        </Field>
      )}
      {isAdmin && queue === "doctor" && (
        <Field id="ob-doctor" label="On behalf of doctor" required>
          <Select value={doctorId} onChange={(e) => setDoctorId(e.target.value)}>
            <option value="">Select a doctor</option>
            {(doctors.data ?? []).map((d) => (
              <option key={d.id} value={d.id}>
                {d.full_name}
              </option>
            ))}
          </Select>
        </Field>
      )}
      <Field id="ob-subject" label="Subject" required>
        <Input value={subject} onChange={(e) => setSubject(e.target.value)} required minLength={2} maxLength={200} />
      </Field>
      <Field id="ob-body" label="Message (visible to the patient)" required>
        <Textarea value={message} onChange={(e) => setMessage(e.target.value)} rows={4} maxLength={4000} required />
      </Field>
      <ErrorAlert message={error} />
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onClose} disabled={busy}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy || !patient || !subject.trim() || !message.trim()}>
          {busy ? "Sending..." : "Send to patient"}
        </Button>
      </div>
    </form>
  );
}
