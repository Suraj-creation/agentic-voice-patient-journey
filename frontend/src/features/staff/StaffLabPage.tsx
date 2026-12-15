import { FlaskConical, Plus, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";

import { api } from "@/api/client";
import { DataTable } from "@/components/common/DataTable";
import { EmptyState, ErrorAlert, ListSkeleton } from "@/components/common/FeedbackStates";
import { Field } from "@/components/common/Field";
import { ResultsTable } from "@/components/common/LabFlag";
import { ConfirmDialog, Modal } from "@/components/common/Modal";
import { PageHeader } from "@/components/common/PageHeader";
import { PatientPicker, type PickedPatient } from "@/components/common/PatientPicker";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/context/AuthContext";
import { localToIso } from "@/lib/care";
import { humanize } from "@/lib/format";
import { formatHospitalDateTimeShort } from "@/lib/hospitalTime";
import { errorText, useLoad } from "@/lib/useLoad";
import type { LabOrderStaffRead, LabOrderStatus, LabResultInput } from "@/types/api";

const STATUSES: LabOrderStatus[] = ["ordered", "scheduled", "sample_collected", "resulted", "released"];
const FLAGS = ["", "normal", "high", "low", "critical"];

type Row = { analyte: string; value: string; unit: string; reference_range: string; flag: string };
const blankRow = (): Row => ({ analyte: "", value: "", unit: "", reference_range: "", flag: "" });

/** Rows that are entirely empty are ignored; a row needs both an analyte and a value. */
export function validateRows(rows: Row[]): { results: LabResultInput[]; error: string | null } {
  const used = rows.filter((r) => Object.values(r).some((v) => v.trim()));
  if (used.length === 0) return { results: [], error: "Enter at least one result." };
  const bad = used.findIndex((r) => !r.analyte.trim() || !r.value.trim());
  if (bad >= 0) return { results: [], error: `Row ${rows.indexOf(used[bad]) + 1} needs both a test name and a value.` };
  return {
    results: used.map((r) => ({
      analyte: r.analyte.trim(),
      value: r.value.trim(),
      unit: r.unit.trim() || null,
      reference_range: r.reference_range.trim() || null,
      flag: r.flag || null,
    })),
    error: null,
  };
}

function ResultsEditor({ order, onUpdated, canEdit }: { order: LabOrderStaffRead; onUpdated: (o: LabOrderStaffRead) => void; canEdit: boolean }) {
  const [rows, setRows] = useState<Row[]>([blankRow()]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [releaseOpen, setReleaseOpen] = useState(false);
  const released = order.status === "released";

  const setRow = (i: number, patch: Partial<Row>) => setRows((rs) => rs.map((r, idx) => (idx === i ? { ...r, ...patch } : r)));

  const save = async () => {
    const { results, error: err } = validateRows(rows);
    if (err) return setError(err);
    setBusy(true);
    setError(null);
    try {
      onUpdated(await api.lab.addResults(order.id, results));
      setRows([blankRow()]);
    } catch (e) {
      setError(errorText(e, "Could not save the results."));
    } finally {
      setBusy(false);
    }
  };

  const release = async () => {
    setBusy(true);
    setError(null);
    try {
      onUpdated(await api.lab.release(order.id));
      setReleaseOpen(false);
    } catch (e) {
      setError(errorText(e, "Could not release the results."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      {order.results.length > 0 ? (
        <DataTable caption="Entered results">
          <ResultsTable results={order.results} />
        </DataTable>
      ) : (
        <p className="text-sm text-ink-3">No results entered yet.</p>
      )}
      {canEdit && !released && (
        <>
          <div className="space-y-2">
            <h3 className="text-sm font-semibold text-ink">Enter results</h3>
            {rows.map((r, i) => (
              <fieldset key={i} className="grid grid-cols-2 gap-2 rounded-lg border border-line p-2.5 sm:grid-cols-[1.5fr_1fr_1fr_1.2fr_1fr_auto]">
                <legend className="sr-only">Result row {i + 1}</legend>
                <Input aria-label={`Test name ${i + 1}`} placeholder="Test" value={r.analyte} onChange={(e) => setRow(i, { analyte: e.target.value })} className="col-span-2 sm:col-span-1" />
                <Input aria-label={`Value ${i + 1}`} placeholder="Value" value={r.value} onChange={(e) => setRow(i, { value: e.target.value })} />
                <Input aria-label={`Unit ${i + 1}`} placeholder="Unit" value={r.unit} onChange={(e) => setRow(i, { unit: e.target.value })} />
                <Input aria-label={`Reference range ${i + 1}`} placeholder="Range" value={r.reference_range} onChange={(e) => setRow(i, { reference_range: e.target.value })} />
                <Select aria-label={`Flag ${i + 1}`} value={r.flag} onChange={(e) => setRow(i, { flag: e.target.value })}>
                  {FLAGS.map((f) => (
                    <option key={f} value={f}>
                      {f ? humanize(f) : "No flag"}
                    </option>
                  ))}
                </Select>
                <Button variant="ghost" size="icon" aria-label={`Remove row ${i + 1}`} disabled={rows.length === 1} onClick={() => setRows((rs) => rs.filter((_, idx) => idx !== i))}>
                  <Trash2 className="h-4 w-4" aria-hidden="true" />
                </Button>
              </fieldset>
            ))}
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" size="sm" className="gap-1.5" onClick={() => setRows((rs) => [...rs, blankRow()])} disabled={rows.length >= 100}>
                <Plus className="h-4 w-4" aria-hidden="true" />
                Add row
              </Button>
              <Button size="sm" onClick={() => void save()} disabled={busy}>
                Save results
              </Button>
            </div>
          </div>
          <ErrorAlert message={error} />
          <div className="rounded-lg border border-line bg-surface-2 p-3">
            <p className="text-sm text-ink-2">Patients see results only after you release them. Released results cannot be changed.</p>
            <Button className="mt-2" size="sm" variant="secondary" disabled={busy || order.results.length === 0} onClick={() => setReleaseOpen(true)}>
              Release to patient
            </Button>
          </div>
        </>
      )}
      <ConfirmDialog
        open={releaseOpen}
        title="Release results to the patient?"
        description={`${order.patient_name} will see these results and be notified. This cannot be undone.`}
        confirmLabel="Release results"
        cancelLabel="Not yet"
        busy={busy}
        error={error}
        onConfirm={() => void release()}
        onClose={() => setReleaseOpen(false)}
      />
    </div>
  );
}

function OrderDrawer({ order, onClose, onUpdated, canEdit }: { order: LabOrderStaffRead | null; onClose: () => void; onUpdated: (o: LabOrderStaffRead) => void; canEdit: boolean }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <Modal open={order !== null} onClose={onClose} side="right" title={order?.test_name ?? "Order"} description={order ? `${order.patient_name} · ${humanize(order.status)}` : undefined}>
      {order && (
        <div className="space-y-5">
          {order.prep_instructions && (
            <p className="rounded-lg border border-info-line bg-info-soft px-3 py-2 text-sm text-info-ink">Prep: {order.prep_instructions}</p>
          )}
          {order.note && <p className="text-sm text-ink-2">Staff note: {order.note}</p>}
          {canEdit && order.status !== "released" && order.status !== "resulted" && (
            <Field id="lab-status" label="Order progress">
              <Select
                value={order.status}
                disabled={busy}
                onChange={async (e) => {
                  setBusy(true);
                  setError(null);
                  try {
                    onUpdated(await api.lab.update(order.id, { status: e.target.value as LabOrderStatus }));
                  } catch (err) {
                    setError(errorText(err, "Could not update the order."));
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                {(["ordered", "scheduled", "sample_collected"] as LabOrderStatus[]).map((s) => (
                  <option key={s} value={s}>
                    {humanize(s)}
                  </option>
                ))}
              </Select>
            </Field>
          )}
          <ErrorAlert message={error} />
          <ResultsEditor key={order.id} order={order} onUpdated={onUpdated} canEdit={canEdit} />
        </div>
      )}
    </Modal>
  );
}

function CreateOrderDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (o: LabOrderStaffRead) => void }) {
  return (
    <Modal open={open} onClose={onClose} title="New lab order" description="Order a test for a patient.">
      <CreateOrderForm onClose={onClose} onCreated={onCreated} />
    </Modal>
  );
}

function CreateOrderForm({ onClose, onCreated }: { onClose: () => void; onCreated: (o: LabOrderStaffRead) => void }) {
  const { user } = useAuth();
  const [patient, setPatient] = useState<PickedPatient | null>(null);
  const [test, setTest] = useState("");
  const [prep, setPrep] = useState("");
  const [when, setWhen] = useState("");
  const [note, setNote] = useState("");
  const [doctorId, setDoctorId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const doctors = useLoad(() => (user?.role === "admin" ? api.doctors.list() : Promise.resolve([])), [user?.role]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!patient) return setError("Choose a patient.");
    setBusy(true);
    setError(null);
    try {
      onCreated(
        await api.lab.create({
          patient_id: patient.id,
          test_name: test.trim(),
          prep_instructions: prep.trim() || null,
          scheduled_at: localToIso(when),
          ordering_doctor_id: doctorId || null,
          note: note.trim() || null,
        })
      );
    } catch (err) {
      setError(errorText(err, "Could not create the order."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <Field id="lo-patient" label="Patient" required>
        <div>
          <PatientPicker value={patient} onChange={setPatient} />
        </div>
      </Field>
      <Field id="lo-test" label="Test name" required>
        <Input value={test} onChange={(e) => setTest(e.target.value)} required minLength={2} maxLength={200} />
      </Field>
      {user?.role === "admin" && (
        <Field id="lo-doctor" label="Ordering doctor (optional)">
          <Select value={doctorId} onChange={(e) => setDoctorId(e.target.value)}>
            <option value="">None</option>
            {(doctors.data ?? []).map((d) => (
              <option key={d.id} value={d.id}>
                {d.full_name}
              </option>
            ))}
          </Select>
        </Field>
      )}
      <Field id="lo-prep" label="Preparation instructions (shown to the patient)">
        <Textarea value={prep} onChange={(e) => setPrep(e.target.value)} rows={2} />
      </Field>
      <Field id="lo-when" label="Sample collection time (optional, IST)">
        <Input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} />
      </Field>
      <Field id="lo-note" label="Staff note (not shown to the patient)">
        <Textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} />
      </Field>
      <ErrorAlert message={error} />
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onClose} disabled={busy}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy || !patient || test.trim().length < 2}>
          Create order
        </Button>
      </div>
    </form>
  );
}

export function StaffLabPage() {
  const { user } = useAuth();
  const [status, setStatus] = useState<LabOrderStatus | "">("");
  const [openId, setOpenId] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const { data, setData, loading, error, reload } = useLoad(() => api.lab.list({ status: status || undefined }), [status], "Could not load lab orders.");
  const orders = useMemo(() => data ?? [], [data]);
  const open = orders.find((o) => o.id === openId) ?? null;
  const canOrder = user?.role === "doctor" || user?.role === "admin";
  const canEdit = user?.role === "lab_technician" || user?.role === "admin";

  const upsert = (o: LabOrderStaffRead) =>
    setData((prev) => {
      const list = prev ?? [];
      return list.some((x) => x.id === o.id) ? list.map((x) => (x.id === o.id ? o : x)) : [o, ...list];
    });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Lab"
        description="Orders, results entry and release. Patients only see results after release."
        actions={canOrder && <Button onClick={() => setCreateOpen(true)}>New lab order</Button>}
      />
      <label className="flex items-center gap-2 text-sm text-ink-2">
        Status
        <Select aria-label="Status filter" className="h-9 w-auto" value={status} onChange={(e) => setStatus(e.target.value as LabOrderStatus | "")}>
          <option value="">All statuses</option>
          {STATUSES.map((s) => (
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
        <ListSkeleton rows={4} label="Loading lab orders" />
      ) : orders.length === 0 && !error ? (
        <EmptyState icon={FlaskConical} title="No lab orders" description="Orders appear here when a doctor orders a test." />
      ) : (
        <DataTable caption="Lab orders">
          <thead>
            <tr>
              <th scope="col">Patient</th>
              <th scope="col">Test</th>
              <th scope="col">Ordered by</th>
              <th scope="col">Status</th>
              <th scope="col">Scheduled</th>
              <th scope="col">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {orders.map((o) => (
              <tr key={o.id}>
                <td className="font-medium">{o.patient_name}</td>
                <td>{o.test_name}</td>
                <td>{o.ordering_doctor_name ?? "-"}</td>
                <td>
                  <StatusBadge status={o.status} />
                </td>
                <td>{o.scheduled_at ? formatHospitalDateTimeShort(o.scheduled_at) : "-"}</td>
                <td className="text-right">
                  <Button size="sm" variant="outline" onClick={() => setOpenId(o.id)}>
                    {canEdit && o.status !== "released" ? "Results" : "View"}
                    <span className="sr-only"> for {o.test_name}, {o.patient_name}</span>
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      )}
      <OrderDrawer order={open} onClose={() => setOpenId(null)} onUpdated={upsert} canEdit={canEdit} />
      <CreateOrderDialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={(o) => {
          upsert(o);
          setCreateOpen(false);
        }}
      />
    </div>
  );
}
