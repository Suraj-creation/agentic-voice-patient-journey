import { Plus, Receipt, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";

import { api } from "@/api/client";
import { DataTable } from "@/components/common/DataTable";
import { EmptyState, ErrorAlert, ListSkeleton } from "@/components/common/FeedbackStates";
import { Field } from "@/components/common/Field";
import { ConfirmDialog, Modal } from "@/components/common/Modal";
import { PageHeader } from "@/components/common/PageHeader";
import { PatientPicker, type PickedPatient } from "@/components/common/PatientPicker";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/context/AuthContext";
import { inr } from "@/lib/care";
import { humanize } from "@/lib/format";
import { formatDateOnly, formatHospitalDate } from "@/lib/hospitalTime";
import { errorText, useLoad } from "@/lib/useLoad";
import type { InvoiceStaffRead, InvoiceStatus, PaymentMethod } from "@/types/api";

const STATUSES: InvoiceStatus[] = ["unpaid", "partially_paid", "paid", "waived"];
const METHODS: PaymentMethod[] = ["counter_cash", "counter_card", "upi_at_counter", "insurance"];

function PaymentForm({ inv, onSaved, onClose }: { inv: InvoiceStaffRead; onSaved: (i: InvoiceStaffRead) => void; onClose: () => void }) {
  const [amount, setAmount] = useState(String(inv.patient_due));
  const [method, setMethod] = useState<PaymentMethod>("counter_cash");
  const [reference, setReference] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const n = Number(amount);
    if (!Number.isInteger(n) || n <= 0) return setError("Enter a whole amount in rupees, more than 0.");
    if (method !== "insurance" && n > inv.patient_due) return setError(`The amount cannot exceed the balance of ${inr(inv.patient_due)}.`);
    setBusy(true);
    setError(null);
    try {
      onSaved(await api.billing.recordPayment(inv.id, { amount: n, method, reference: reference.trim() || null }));
      onClose();
    } catch (err) {
      setError(errorText(err, "Could not record the payment."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <p className="text-sm text-ink-2">
        {inv.patient_name} · balance <span className="font-semibold tabular-nums text-ink">{inr(inv.patient_due)}</span>
      </p>
      <Field id="pay-amount" label="Amount received (INR)" required>
        <Input type="number" min={1} step={1} inputMode="numeric" value={amount} onChange={(e) => setAmount(e.target.value)} required />
      </Field>
      <Field id="pay-method" label="Method" required>
        <Select value={method} onChange={(e) => setMethod(e.target.value as PaymentMethod)}>
          {METHODS.map((m) => (
            <option key={m} value={m}>
              {humanize(m)}
            </option>
          ))}
        </Select>
      </Field>
      <Field id="pay-ref" label="Receipt or reference (optional)">
        <Input value={reference} onChange={(e) => setReference(e.target.value)} maxLength={64} />
      </Field>
      <ErrorAlert message={error} />
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onClose} disabled={busy}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy}>
          Record payment
        </Button>
      </div>
    </form>
  );
}

type Line = { description: string; amount: string };

function CreateForm({ known, onCreated, onClose }: { known: PickedPatient[]; onCreated: (i: InvoiceStaffRead) => void; onClose: () => void }) {
  const [patient, setPatient] = useState<PickedPatient | null>(null);
  const [lines, setLines] = useState<Line[]>([{ description: "", amount: "" }]);
  const [insurance, setInsurance] = useState("0");
  const [due, setDue] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const total = lines.reduce((t, l) => t + (Number(l.amount) || 0), 0);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!patient) return setError("Choose a patient.");
    const used = lines.filter((l) => l.description.trim() || l.amount.trim());
    if (used.length === 0) return setError("Add at least one line item.");
    const items = [];
    for (const l of used) {
      const a = Number(l.amount);
      if (!l.description.trim() || !Number.isInteger(a) || a < 0) return setError("Each line needs a description and a whole amount of 0 or more.");
      items.push({ description: l.description.trim(), amount: a });
    }
    const ins = Number(insurance || 0);
    if (!Number.isInteger(ins) || ins < 0) return setError("Insurance cover must be a whole amount, 0 or more.");
    if (ins > total) return setError("Insurance cover cannot exceed the invoice total.");
    setBusy(true);
    setError(null);
    try {
      onCreated(await api.billing.create({ patient_id: patient.id, items, insurance_covered: ins, due_date: due || null, note: note.trim() || null }));
      onClose();
    } catch (err) {
      setError(errorText(err, "Could not create the invoice."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <Field id="inv-patient" label="Patient" required hint={known.length === 0 ? "Billing accounts can only pick patients who already have an invoice or message." : undefined}>
        <div>
          <PatientPicker value={patient} onChange={setPatient} known={known} />
        </div>
      </Field>
      <div className="space-y-2">
        <h3 className="text-sm font-semibold text-ink">Line items</h3>
        {lines.map((l, i) => (
          <div key={i} className="grid grid-cols-[1fr_7rem_auto] items-center gap-2">
            <Input aria-label={`Description ${i + 1}`} placeholder="Description" value={l.description} onChange={(e) => setLines((ls) => ls.map((x, idx) => (idx === i ? { ...x, description: e.target.value } : x)))} />
            <Input aria-label={`Amount ${i + 1}`} placeholder="INR" inputMode="numeric" value={l.amount} onChange={(e) => setLines((ls) => ls.map((x, idx) => (idx === i ? { ...x, amount: e.target.value } : x)))} />
            <Button variant="ghost" size="icon" aria-label={`Remove line ${i + 1}`} disabled={lines.length === 1} onClick={() => setLines((ls) => ls.filter((_, idx) => idx !== i))}>
              <Trash2 className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        ))}
        <Button variant="outline" size="sm" className="gap-1.5" onClick={() => setLines((ls) => [...ls, { description: "", amount: "" }])} disabled={lines.length >= 50}>
          <Plus className="h-4 w-4" aria-hidden="true" />
          Add line
        </Button>
        <p className="text-sm text-ink-2">
          Total <span className="font-semibold tabular-nums text-ink">{inr(total)}</span>
        </p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field id="inv-ins" label="Insurance covered (INR)">
          <Input inputMode="numeric" value={insurance} onChange={(e) => setInsurance(e.target.value)} />
        </Field>
        <Field id="inv-due" label="Due date (optional)">
          <Input type="date" value={due} onChange={(e) => setDue(e.target.value)} />
        </Field>
      </div>
      <Field id="inv-note" label="Staff note (not shown to the patient)">
        <Textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} />
      </Field>
      <ErrorAlert message={error} />
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onClose} disabled={busy}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy}>
          Create invoice
        </Button>
      </div>
    </form>
  );
}

export function StaffBillingPage() {
  const { user } = useAuth();
  const [status, setStatus] = useState<InvoiceStatus | "">("");
  const [payId, setPayId] = useState<string | null>(null);
  const [waiveId, setWaiveId] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const { data, setData, loading, error, reload } = useLoad(() => api.billing.list({ status: status || undefined }), [status], "Could not load invoices.");
  const known = useLoad(
    async () => {
      const m = new Map<string, PickedPatient>();
      const [all, tasks] = await Promise.all([api.billing.list(), user?.role === "billing" ? api.care.inbox({ limit: 200 }).catch(() => []) : Promise.resolve([])]);
      for (const i of all) m.set(i.patient_id, { id: i.patient_id, name: i.patient_name, code: "" });
      for (const t of tasks) m.set(t.patient_id, { id: t.patient_id, name: t.patient_name, code: t.patient_code });
      return [...m.values()];
    },
    [user?.role]
  );
  const list = useMemo(() => data ?? [], [data]);
  const payTarget = list.find((i) => i.id === payId) ?? null;
  const waiveTarget = list.find((i) => i.id === waiveId) ?? null;
  const outstanding = list.filter((i) => i.status === "unpaid" || i.status === "partially_paid").reduce((t, i) => t + i.patient_due, 0);

  const upsert = (inv: InvoiceStaffRead) =>
    setData((prev) => {
      const l = prev ?? [];
      return l.some((x) => x.id === inv.id) ? l.map((x) => (x.id === inv.id ? inv : x)) : [inv, ...l];
    });

  const waive = async () => {
    if (!waiveTarget) return;
    setBusy(true);
    setActionError(null);
    try {
      upsert(await api.billing.waive(waiveTarget.id));
      setWaiveId(null);
    } catch (err) {
      setActionError(errorText(err, "Could not waive the invoice."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Billing"
        description="Invoices, counter payments and waivers. There is no online payment: patients pay at the counter and you record it here."
        actions={<Button onClick={() => setCreateOpen(true)}>Create invoice</Button>}
      />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-sm text-ink-2">
          Status
          <Select aria-label="Status filter" className="h-9 w-auto" value={status} onChange={(e) => setStatus(e.target.value as InvoiceStatus | "")}>
            <option value="">All statuses</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {humanize(s)}
              </option>
            ))}
          </Select>
        </label>
        {data && <p className="text-sm text-ink-2">Outstanding in this list: <span className="font-semibold tabular-nums text-ink">{inr(outstanding)}</span></p>}
      </div>
      <ErrorAlert message={error} />
      {error && (
        <Button variant="outline" size="sm" onClick={() => void reload()}>
          Retry
        </Button>
      )}
      {loading && !data ? (
        <ListSkeleton rows={4} label="Loading invoices" />
      ) : list.length === 0 && !error ? (
        <EmptyState icon={Receipt} title="No invoices" description="Create an invoice for a patient to get started." />
      ) : (
        <DataTable caption="Invoices">
          <thead>
            <tr>
              <th scope="col">Patient</th>
              <th scope="col">Date</th>
              <th scope="col">Items</th>
              <th scope="col" className="num">Total</th>
              <th scope="col" className="num">Insurance</th>
              <th scope="col" className="num">Due</th>
              <th scope="col">Status</th>
              <th scope="col">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {list.map((i) => {
              const settled = i.status === "paid" || i.status === "waived";
              return (
                <tr key={i.id}>
                  <td className="font-medium">{i.patient_name}</td>
                  <td className="whitespace-nowrap">
                    {formatHospitalDate(i.created_at)}
                    {i.due_date && <div className="text-caption text-ink-3">Due {formatDateOnly(i.due_date)}</div>}
                  </td>
                  <td className="max-w-[16rem] truncate">{i.items.map((x) => x.description).join(", ")}</td>
                  <td className="num whitespace-nowrap">{inr(i.total)}</td>
                  <td className="num whitespace-nowrap">{inr(i.insurance_covered)}</td>
                  <td className="num whitespace-nowrap font-semibold">{inr(i.patient_due)}</td>
                  <td>
                    <StatusBadge status={i.status} />
                  </td>
                  <td className="whitespace-nowrap text-right">
                    <Button size="sm" variant="outline" disabled={settled} onClick={() => setPayId(i.id)}>
                      Record payment<span className="sr-only"> for {i.patient_name}</span>
                    </Button>{" "}
                    <Button size="sm" variant="ghost" disabled={settled} onClick={() => { setActionError(null); setWaiveId(i.id); }}>
                      Waive<span className="sr-only"> invoice for {i.patient_name}</span>
                    </Button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </DataTable>
      )}
      <Modal open={payTarget !== null} onClose={() => setPayId(null)} title="Record counter payment" size="sm">
        {payTarget && <PaymentForm inv={payTarget} onSaved={upsert} onClose={() => setPayId(null)} />}
      </Modal>
      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="Create invoice" side="right">
        <CreateForm known={known.data ?? []} onCreated={upsert} onClose={() => setCreateOpen(false)} />
      </Modal>
      <ConfirmDialog
        open={waiveTarget !== null}
        title="Waive this invoice?"
        description={waiveTarget ? `${waiveTarget.patient_name} will owe nothing on this invoice (${inr(waiveTarget.patient_due)} outstanding). This is recorded in the audit log.` : undefined}
        confirmLabel="Waive invoice"
        destructive
        busy={busy}
        error={actionError}
        onConfirm={() => void waive()}
        onClose={() => setWaiveId(null)}
      />
    </div>
  );
}
