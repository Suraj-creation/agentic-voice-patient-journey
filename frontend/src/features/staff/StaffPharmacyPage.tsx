import { Pill, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { api } from "@/api/client";
import { DataTable } from "@/components/common/DataTable";
import { EmptyState, ErrorAlert, ListSkeleton } from "@/components/common/FeedbackStates";
import { Field } from "@/components/common/Field";
import { Modal } from "@/components/common/Modal";
import { PageHeader } from "@/components/common/PageHeader";
import { PatientPicker, type PickedPatient } from "@/components/common/PatientPicker";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/context/AuthContext";
import { itemLine } from "@/features/patient/PrescriptionsPage";
import { inr } from "@/lib/care";
import { humanize } from "@/lib/format";
import { formatHospitalDate } from "@/lib/hospitalTime";
import { errorText, useLoad } from "@/lib/useLoad";
import type { PrescriptionItem, PrescriptionStaffRead, PrescriptionStatus } from "@/types/api";

const ALL: PrescriptionStatus[] = ["issued", "sent_to_pharmacy", "ready", "dispensed", "cancelled"];
const DOCTOR_OPTIONS: PrescriptionStatus[] = ["issued", "sent_to_pharmacy", "cancelled"];

function ManageForm({ rx, onSaved, onClose }: { rx: PrescriptionStaffRead; onSaved: (r: PrescriptionStaffRead) => void; onClose: () => void }) {
  const { user } = useAuth();
  const pharmacy = user?.role === "pharmacist" || user?.role === "admin";
  const [status, setStatus] = useState<PrescriptionStatus>(rx.status);
  const [quote, setQuote] = useState(rx.quote_total?.toString() ?? "");
  const [note, setNote] = useState(rx.pharmacy_note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const payload: Parameters<typeof api.pharmacy.update>[1] = {};
    if (status !== rx.status) payload.status = status;
    if (pharmacy) {
      if (quote.trim() !== (rx.quote_total?.toString() ?? "")) {
        const n = Number(quote);
        if (!Number.isInteger(n) || n < 0) return setError("The quote must be a whole number of rupees, 0 or more.");
        payload.quote_total = n;
      }
      if (note !== (rx.pharmacy_note ?? "")) payload.pharmacy_note = note;
    }
    if (Object.keys(payload).length === 0) return onClose();
    setBusy(true);
    setError(null);
    try {
      onSaved(await api.pharmacy.update(rx.id, payload));
      onClose();
    } catch (err) {
      setError(errorText(err, "Could not update the prescription."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <ul className="divide-y divide-line rounded-lg border border-line">
        {rx.items.map((i, idx) => (
          <li key={idx} className="px-3 py-2">
            <div className="text-sm font-semibold text-ink">{i.drug}</div>
            <div className="text-caption text-ink-3">{itemLine(i)}</div>
          </li>
        ))}
      </ul>
      <Field id="rx-status" label="Status">
        <Select value={status} onChange={(e) => setStatus(e.target.value as PrescriptionStatus)}>
          {(pharmacy ? ALL : DOCTOR_OPTIONS.includes(rx.status) ? DOCTOR_OPTIONS : [rx.status, ...DOCTOR_OPTIONS]).map((s) => (
            <option key={s} value={s}>
              {humanize(s)}
            </option>
          ))}
        </Select>
      </Field>
      {pharmacy && (
        <>
          <Field id="rx-quote" label="Quote total (INR)" hint="Shown to the patient. Pharmacy only.">
            <Input type="number" min={0} step={1} inputMode="numeric" value={quote} onChange={(e) => setQuote(e.target.value)} />
          </Field>
          <Field id="rx-note" label="Note to the patient">
            <Textarea value={note} onChange={(e) => setNote(e.target.value)} rows={3} maxLength={1000} />
          </Field>
        </>
      )}
      <ErrorAlert message={error} />
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onClose} disabled={busy}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy}>
          Save changes
        </Button>
      </div>
    </form>
  );
}

type ItemRow = { drug: string; strength: string; form: string; dose: string; frequency: string; duration: string; quantity: string };
const blank = (): ItemRow => ({ drug: "", strength: "", form: "", dose: "", frequency: "", duration: "", quantity: "" });

function IssueForm({ onIssued, onClose }: { onIssued: (r: PrescriptionStaffRead) => void; onClose: () => void }) {
  const [patient, setPatient] = useState<PickedPatient | null>(null);
  const [rows, setRows] = useState<ItemRow[]>([blank()]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (i: number, p: Partial<ItemRow>) => setRows((rs) => rs.map((r, idx) => (idx === i ? { ...r, ...p } : r)));

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!patient) return setError("Choose a patient.");
    const used = rows.filter((r) => Object.values(r).some((v) => v.trim()));
    if (used.length === 0 || used.some((r) => !r.drug.trim())) return setError("Every medicine needs a drug name.");
    const items: PrescriptionItem[] = [];
    for (const r of used) {
      const q = r.quantity.trim() ? Number(r.quantity) : null;
      if (q !== null && (!Number.isInteger(q) || q < 1)) return setError("Quantity must be a whole number, 1 or more.");
      items.push({
        drug: r.drug.trim(),
        strength: r.strength.trim() || null,
        form: r.form.trim() || null,
        dose: r.dose.trim() || null,
        frequency: r.frequency.trim() || null,
        duration: r.duration.trim() || null,
        quantity: q,
      });
    }
    setBusy(true);
    setError(null);
    try {
      onIssued(await api.pharmacy.create({ patient_id: patient.id, items }));
      onClose();
    } catch (err) {
      setError(errorText(err, "Could not issue the prescription."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <Field id="rx-patient" label="Patient" required>
        <div>
          <PatientPicker value={patient} onChange={setPatient} />
        </div>
      </Field>
      <div className="space-y-2">
        <h3 className="text-sm font-semibold text-ink">Medicines</h3>
        {rows.map((r, i) => (
          <fieldset key={i} className="grid grid-cols-2 gap-2 rounded-lg border border-line p-2.5">
            <legend className="sr-only">Medicine {i + 1}</legend>
            <Input aria-label={`Drug ${i + 1}`} placeholder="Drug" value={r.drug} onChange={(e) => set(i, { drug: e.target.value })} className="col-span-2" />
            <Input aria-label={`Strength ${i + 1}`} placeholder="Strength (10 mg)" value={r.strength} onChange={(e) => set(i, { strength: e.target.value })} />
            <Input aria-label={`Form ${i + 1}`} placeholder="Form (tablet)" value={r.form} onChange={(e) => set(i, { form: e.target.value })} />
            <Input aria-label={`Dose ${i + 1}`} placeholder="Dose" value={r.dose} onChange={(e) => set(i, { dose: e.target.value })} />
            <Input aria-label={`Frequency ${i + 1}`} placeholder="Frequency" value={r.frequency} onChange={(e) => set(i, { frequency: e.target.value })} />
            <Input aria-label={`Duration ${i + 1}`} placeholder="Duration" value={r.duration} onChange={(e) => set(i, { duration: e.target.value })} />
            <Input aria-label={`Quantity ${i + 1}`} placeholder="Quantity" inputMode="numeric" value={r.quantity} onChange={(e) => set(i, { quantity: e.target.value })} />
            <Button variant="ghost" size="sm" className="col-span-2 justify-self-end gap-1.5" disabled={rows.length === 1} onClick={() => setRows((rs) => rs.filter((_, idx) => idx !== i))}>
              <Trash2 className="h-4 w-4" aria-hidden="true" />
              Remove medicine {i + 1}
            </Button>
          </fieldset>
        ))}
        <Button variant="outline" size="sm" className="gap-1.5" onClick={() => setRows((rs) => [...rs, blank()])} disabled={rows.length >= 30}>
          <Plus className="h-4 w-4" aria-hidden="true" />
          Add medicine
        </Button>
      </div>
      <ErrorAlert message={error} />
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onClose} disabled={busy}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy}>
          Issue prescription
        </Button>
      </div>
    </form>
  );
}

export function StaffPharmacyPage() {
  const { user } = useAuth();
  const [status, setStatus] = useState<PrescriptionStatus | "">("");
  const [manageId, setManageId] = useState<string | null>(null);
  const [issueOpen, setIssueOpen] = useState(false);
  const { data, setData, loading, error, reload } = useLoad(() => api.pharmacy.list({ status: status || undefined }), [status], "Could not load prescriptions.");
  const list = data ?? [];
  const managed = list.find((r) => r.id === manageId) ?? null;

  const upsert = (r: PrescriptionStaffRead) =>
    setData((prev) => {
      const l = prev ?? [];
      return l.some((x) => x.id === r.id) ? l.map((x) => (x.id === r.id ? r : x)) : [r, ...l];
    });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Pharmacy"
        description="Prescriptions awaiting dispensing, quotes and notes. Refill requests arrive in the care inbox."
        actions={user?.role === "doctor" && <Button onClick={() => setIssueOpen(true)}>Issue prescription</Button>}
      />
      <label className="flex items-center gap-2 text-sm text-ink-2">
        Status
        <Select aria-label="Status filter" className="h-9 w-auto" value={status} onChange={(e) => setStatus(e.target.value as PrescriptionStatus | "")}>
          <option value="">All statuses</option>
          {ALL.map((s) => (
            <option key={s} value={s}>
              {humanize(s)}
            </option>
          ))}
        </Select>
      </label>
      <ErrorAlert message={error} />
      {error && (
        <Button variant="outline" size="sm" onClick={() => void reload()}>
          Retry
        </Button>
      )}
      {loading && !data ? (
        <ListSkeleton rows={4} label="Loading prescriptions" />
      ) : list.length === 0 && !error ? (
        <EmptyState icon={Pill} title="No prescriptions" description="Prescriptions appear here once a doctor issues them." />
      ) : (
        <DataTable caption="Prescriptions">
          <thead>
            <tr>
              <th scope="col">Patient</th>
              <th scope="col">Medicines</th>
              <th scope="col">Issued</th>
              <th scope="col">Status</th>
              <th scope="col" className="num">Quote</th>
              <th scope="col">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {list.map((r) => (
              <tr key={r.id}>
                <td className="font-medium">{r.patient_name}</td>
                <td>{r.items.map((i) => i.drug).join(", ")}</td>
                <td>
                  {formatHospitalDate(r.issued_at)}
                  {r.doctor_name && <div className="text-caption text-ink-3">{r.doctor_name}</div>}
                </td>
                <td>
                  <StatusBadge status={r.status} />
                </td>
                <td className="num whitespace-nowrap">{r.quote_total !== null ? inr(r.quote_total) : "-"}</td>
                <td className="text-right">
                  <Button size="sm" variant="outline" onClick={() => setManageId(r.id)}>
                    Manage<span className="sr-only"> prescription for {r.patient_name}</span>
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      )}
      <Modal open={managed !== null} onClose={() => setManageId(null)} title="Manage prescription" description={managed?.patient_name} side="right">
        {managed && <ManageForm key={managed.id} rx={managed} onSaved={upsert} onClose={() => setManageId(null)} />}
      </Modal>
      <Modal open={issueOpen} onClose={() => setIssueOpen(false)} title="Issue prescription" side="right">
        <IssueForm onIssued={upsert} onClose={() => setIssueOpen(false)} />
      </Modal>
    </div>
  );
}
