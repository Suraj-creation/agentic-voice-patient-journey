import { Plus } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "@/api/client";
import { DataTable } from "@/components/common/DataTable";
import { EmptyState, ErrorAlert, ListSkeleton } from "@/components/common/FeedbackStates";
import { Field } from "@/components/common/Field";
import { Modal } from "@/components/common/Modal";
import { PageHeader } from "@/components/common/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { useAuth } from "@/context/AuthContext";
import { TemporaryPasswordDialog } from "@/features/staff/admin/TemporaryPasswordDialog";
import { humanize } from "@/lib/format";
import { formatHospitalDate } from "@/lib/hospitalTime";
import { errorText, useLoad } from "@/lib/useLoad";
import { cn } from "@/lib/utils";
import { STAFF_ROLES, type AdminUserRead, type UserRole } from "@/types/api";

function CreateStaffForm({ onCreated, onClose }: { onCreated: (email: string, password: string) => void; onClose: () => void }) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState<UserRole>("receptionist");
  const [doctorId, setDoctorId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const doctors = useLoad(() => api.admin.doctors.list(), [], "Could not load doctors.");
  const unlinked = (doctors.data ?? []).filter((d) => !d.user_id);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api.admin.users.create({ email: email.trim(), full_name: name.trim(), role, doctor_id: role === "doctor" && doctorId ? doctorId : null });
      onCreated(res.user.email, res.temporary_password);
    } catch (err) {
      setError(errorText(err, "Could not create the account."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <Field id="su-name" label="Full name" required>
        <Input value={name} onChange={(e) => setName(e.target.value)} required minLength={2} maxLength={150} />
      </Field>
      <Field id="su-email" label="Work email" required>
        <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
      </Field>
      <Field id="su-role" label="Role" required>
        <Select value={role} onChange={(e) => setRole(e.target.value as UserRole)}>
          {STAFF_ROLES.map((r) => (
            <option key={r} value={r}>
              {humanize(r)}
            </option>
          ))}
        </Select>
      </Field>
      {role === "doctor" && (
        <Field id="su-doc" label="Link to doctor profile (optional)" hint="A doctor login needs a linked profile to see assigned requests.">
          <Select value={doctorId} onChange={(e) => setDoctorId(e.target.value)}>
            <option value="">No link</option>
            {unlinked.map((d) => (
              <option key={d.id} value={d.id}>
                {d.full_name} ({d.specialisation})
              </option>
            ))}
          </Select>
        </Field>
      )}
      <ErrorAlert message={error} />
      <p className="text-caption text-ink-3">A temporary password is generated. You will see it once after creating the account.</p>
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onClose} disabled={busy}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy}>
          Create account
        </Button>
      </div>
    </form>
  );
}

function StaffTab() {
  const { user: me } = useAuth();
  const [q, setQ] = useState("");
  const [role, setRole] = useState<UserRole | "">("");
  const [createOpen, setCreateOpen] = useState(false);
  const [issued, setIssued] = useState<{ email: string; password: string } | null>(null);
  const [rowError, setRowError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const { data, setData, loading, error, reload } = useLoad(() => api.admin.users.list({ q: q.trim() || undefined, role: role || undefined }), [q, role], "Could not load accounts.");

  const patch = async (u: AdminUserRead, body: { role?: UserRole; is_active?: boolean }) => {
    setBusyId(u.id);
    setRowError(null);
    try {
      const updated = await api.admin.users.update(u.id, body);
      setData((prev) => (prev ?? []).map((x) => (x.id === u.id ? updated : x)));
    } catch (err) {
      setRowError(errorText(err, "Could not update the account."));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <Field id="usr-q" label="Search" className="min-w-[12rem] flex-1">
          <Input placeholder="Name or email" value={q} onChange={(e) => setQ(e.target.value)} />
        </Field>
        <Field id="usr-role" label="Role">
          <Select value={role} onChange={(e) => setRole(e.target.value as UserRole | "")}>
            <option value="">All roles</option>
            {STAFF_ROLES.map((r) => (
              <option key={r} value={r}>
                {humanize(r)}
              </option>
            ))}
          </Select>
        </Field>
        <Button className="gap-1.5" onClick={() => setCreateOpen(true)}>
          <Plus className="h-4 w-4" aria-hidden="true" />
          Create staff account
        </Button>
      </div>
      <ErrorAlert message={error ?? rowError} />
      {loading && !data ? (
        <ListSkeleton rows={5} label="Loading accounts" />
      ) : (data ?? []).length === 0 && !error ? (
        <EmptyState title="No accounts match" description="Change the filters or create an account." />
      ) : (
        <DataTable caption="Staff accounts">
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">Email</th>
              <th scope="col">Role</th>
              <th scope="col">Status</th>
              <th scope="col">Created</th>
              <th scope="col">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {(data ?? []).map((u) => {
              const self = u.id === me?.id;
              return (
                <tr key={u.id}>
                  <td className="font-medium">{u.full_name}{self && <span className="ml-1.5 text-caption text-ink-3">(you)</span>}</td>
                  <td className="break-all">{u.email}</td>
                  <td>
                    <Select aria-label={`Role for ${u.full_name}`} className="h-9 w-auto" value={u.role} disabled={busyId === u.id || self} onChange={(e) => void patch(u, { role: e.target.value as UserRole })}>
                      {STAFF_ROLES.map((r) => (
                        <option key={r} value={r}>
                          {humanize(r)}
                        </option>
                      ))}
                    </Select>
                  </td>
                  <td>{u.is_active ? <Badge variant="success">Active</Badge> : <Badge variant="secondary">Deactivated</Badge>}</td>
                  <td>{formatHospitalDate(u.created_at)}</td>
                  <td className="text-right">
                    <Button size="sm" variant="outline" disabled={busyId === u.id || (self && u.is_active)} onClick={() => void patch(u, { is_active: !u.is_active })}>
                      {u.is_active ? "Deactivate" : "Activate"}
                      <span className="sr-only"> {u.full_name}</span>
                    </Button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </DataTable>
      )}
      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="Create staff account">
        <CreateStaffForm
          onClose={() => setCreateOpen(false)}
          onCreated={(email, password) => {
            setCreateOpen(false);
            setIssued({ email, password });
            void reload();
          }}
        />
      </Modal>
      <TemporaryPasswordDialog email={issued?.email ?? null} password={issued?.password ?? null} onClose={() => setIssued(null)} />
    </div>
  );
}

function PatientsTab() {
  const [q, setQ] = useState("");
  const { data, loading, error } = useLoad(() => api.admin.patients(q.trim() || undefined, 50), [q], "Could not load patients.");
  return (
    <div className="space-y-4">
      <Field id="pat-q" label="Search patients" hint="Name, patient code, email or phone. Shows up to 50.">
        <Input value={q} onChange={(e) => setQ(e.target.value)} />
      </Field>
      <ErrorAlert message={error} />
      {loading && !data ? (
        <ListSkeleton rows={5} label="Loading patients" />
      ) : (data ?? []).length === 0 && !error ? (
        <EmptyState title="No patients found" description="Try another name, code, email or phone." />
      ) : (
        <DataTable caption="Patients">
          <thead>
            <tr>
              <th scope="col">Code</th>
              <th scope="col">Name</th>
              <th scope="col">Email</th>
              <th scope="col">Phone</th>
              <th scope="col">Portal account</th>
            </tr>
          </thead>
          <tbody>
            {(data ?? []).map((p) => (
              <tr key={p.id}>
                <td className="font-mono text-xs">{p.patient_code}</td>
                <td className="font-medium">
                  <Link to={`/staff/patients/${p.id}`} className="text-brand-800 hover:underline">
                    {p.first_name} {p.last_name}
                  </Link>
                </td>
                <td className="break-all">{p.email ?? "-"}</td>
                <td>{p.phone ?? "-"}</td>
                <td>{p.user_id ? <Badge variant="success">Has login</Badge> : <Badge variant="secondary">Record only</Badge>}</td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      )}
    </div>
  );
}

export function AdminUsersPage() {
  const [tab, setTab] = useState<"staff" | "patients">("staff");
  return (
    <div className="space-y-5">
      <PageHeader title="People" description="Staff accounts and patient records." />
      <div role="tablist" aria-label="People sections" className="flex gap-1 border-b border-line">
        {(["staff", "patients"] as const).map((t) => (
          <button
            key={t}
            role="tab"
            type="button"
            aria-selected={tab === t}
            onClick={() => setTab(t)}
            className={cn("-mb-px h-10 cursor-pointer border-b-2 px-4 text-sm font-semibold capitalize", tab === t ? "border-brand-700 text-brand-800" : "border-transparent text-ink-3 hover:text-ink")}
          >
            {t}
          </button>
        ))}
      </div>
      {tab === "staff" ? <StaffTab /> : <PatientsTab />}
    </div>
  );
}
