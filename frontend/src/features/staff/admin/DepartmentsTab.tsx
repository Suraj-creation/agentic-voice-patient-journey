import { Plus } from "lucide-react";
import { useState } from "react";

import { api } from "@/api/client";
import { ChipInput } from "@/components/common/ChipInput";
import { DataTable } from "@/components/common/DataTable";
import { EmptyState, ErrorAlert, ListSkeleton } from "@/components/common/FeedbackStates";
import { Field } from "@/components/common/Field";
import { ConfirmDialog, Modal } from "@/components/common/Modal";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { errorText, useLoad } from "@/lib/useLoad";
import type { DepartmentAdminRead } from "@/types/api";

function DepartmentForm({ dept, onSaved, onDeleted, onClose }: { dept: DepartmentAdminRead | null; onSaved: () => void; onDeleted: () => void; onClose: () => void }) {
  const [code, setCode] = useState(dept?.code ?? "");
  const [name, setName] = useState(dept?.name ?? "");
  const [description, setDescription] = useState(dept?.description ?? "");
  const [floor, setFloor] = useState(dept?.floor_location ?? "");
  const [keywords, setKeywords] = useState<string[]>(dept?.symptom_keywords ?? []);
  const [isOpd, setIsOpd] = useState(dept?.is_opd ?? true);
  const [active, setActive] = useState(dept?.is_active ?? true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body = { name: name.trim(), description: description.trim() || null, floor_location: floor.trim() || null, symptom_keywords: keywords, is_opd: isOpd, is_active: active };
      if (dept) await api.admin.departments.update(dept.id, body);
      else await api.admin.departments.create({ code: code.trim(), ...body });
      onSaved();
    } catch (err) {
      setError(errorText(err, "Could not save the department."));
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!dept) return;
    setBusy(true);
    setError(null);
    try {
      await api.admin.departments.remove(dept.id);
      onDeleted();
    } catch (err) {
      setConfirmDelete(false);
      setError(errorText(err, "Could not delete the department."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      {!dept && (
        <Field id="dep-code" label="Code" required hint="Short unique code, for example CARD.">
          <Input value={code} onChange={(e) => setCode(e.target.value)} required minLength={2} maxLength={32} />
        </Field>
      )}
      <Field id="dep-name" label="Name" required>
        <Input value={name} onChange={(e) => setName(e.target.value)} required minLength={2} maxLength={120} />
      </Field>
      <Field id="dep-desc" label="Description">
        <Textarea value={description} onChange={(e) => setDescription(e.target.value)} maxLength={500} rows={3} />
      </Field>
      <Field id="dep-floor" label="Floor or location">
        <Input value={floor} onChange={(e) => setFloor(e.target.value)} maxLength={100} />
      </Field>
      <Field id="dep-kw" label="Symptom keywords" hint="Words patients use. The assistant matches symptoms to this department.">
        <ChipInput id="dep-kw" value={keywords} onChange={setKeywords} label="Symptom keywords" placeholder="chest pain, palpitations" />
      </Field>
      <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={isOpd} onChange={(e) => setIsOpd(e.target.checked)} />
          Outpatient (patients can book)
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} />
          Active
        </label>
      </div>
      <ErrorAlert message={error} />
      <div className="flex flex-wrap justify-between gap-2">
        {dept ? (
          <Button variant="ghost" className="text-danger-ink" onClick={() => setConfirmDelete(true)} disabled={busy}>
            Delete department
          </Button>
        ) : (
          <span />
        )}
        <div className="flex gap-2">
          <Button variant="outline" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" disabled={busy}>
            {dept ? "Save changes" : "Create department"}
          </Button>
        </div>
      </div>
      <ConfirmDialog
        open={confirmDelete}
        title="Delete this department?"
        description="Departments with doctors or appointments cannot be deleted. Mark them inactive instead."
        confirmLabel="Delete department"
        destructive
        busy={busy}
        onConfirm={() => void remove()}
        onClose={() => setConfirmDelete(false)}
      />
    </form>
  );
}

export function DepartmentsTab() {
  const { data, loading, error, reload } = useLoad(() => api.admin.departments.list(), [], "Could not load departments.");
  const [editing, setEditing] = useState<DepartmentAdminRead | "new" | null>(null);
  const close = () => setEditing(null);
  const done = () => {
    close();
    void reload();
  };

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <Button size="sm" className="gap-1.5" onClick={() => setEditing("new")}>
          <Plus className="h-4 w-4" aria-hidden="true" />
          New department
        </Button>
      </div>
      <ErrorAlert message={error} />
      {loading && !data ? (
        <ListSkeleton rows={5} label="Loading departments" />
      ) : (data ?? []).length === 0 && !error ? (
        <EmptyState title="No departments" description="Create the first department." />
      ) : (
        <DataTable caption="Departments">
          <thead>
            <tr>
              <th scope="col">Code</th>
              <th scope="col">Name</th>
              <th scope="col">Location</th>
              <th scope="col">Type</th>
              <th scope="col">Status</th>
              <th scope="col">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {(data ?? []).map((d) => (
              <tr key={d.id}>
                <td className="font-mono text-xs">{d.code}</td>
                <td className="font-medium">{d.name}</td>
                <td>{d.floor_location ?? "-"}</td>
                <td>{d.is_opd ? "Outpatient" : "Service"}</td>
                <td>{d.is_active ? <Badge variant="success">Active</Badge> : <Badge variant="secondary">Inactive</Badge>}</td>
                <td className="text-right">
                  <Button size="sm" variant="outline" onClick={() => setEditing(d)}>
                    Edit<span className="sr-only"> {d.name}</span>
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      )}
      <Modal open={editing !== null} onClose={close} side="right" title={editing === "new" ? "New department" : "Edit department"} description={editing && editing !== "new" ? editing.name : undefined}>
        {editing !== null && <DepartmentForm key={editing === "new" ? "new" : editing.id} dept={editing === "new" ? null : editing} onSaved={done} onDeleted={done} onClose={close} />}
      </Modal>
    </div>
  );
}
