import { Plus } from "lucide-react";
import { useState } from "react";

import { api } from "@/api/client";
import { ChipInput, ToggleChips } from "@/components/common/ChipInput";
import { DataTable } from "@/components/common/DataTable";
import { EmptyState, ErrorAlert, ListSkeleton } from "@/components/common/FeedbackStates";
import { Field } from "@/components/common/Field";
import { Modal } from "@/components/common/Modal";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { AvailabilityEditor } from "@/features/staff/admin/AvailabilityEditor";
import { inr } from "@/lib/care";
import { errorText, useLoad } from "@/lib/useLoad";
import { cn } from "@/lib/utils";
import type { DepartmentAdminRead, DoctorAdminRead, DoctorCreateInput } from "@/types/api";

const MODES = [
  { value: "in_person", label: "In person" },
  { value: "video", label: "Video" },
  { value: "phone", label: "Phone" },
];

function ProfileForm({ doctor, departments, onSaved, onClose }: { doctor: DoctorAdminRead | null; departments: DepartmentAdminRead[]; onSaved: (d: DoctorAdminRead) => void; onClose: () => void }) {
  const [code, setCode] = useState(doctor?.doctor_code ?? "");
  const [deptId, setDeptId] = useState(doctor?.department_id ?? "");
  const [name, setName] = useState(doctor?.full_name ?? "");
  const [spec, setSpec] = useState(doctor?.specialisation ?? "");
  const [quals, setQuals] = useState(doctor?.qualifications ?? "");
  const [years, setYears] = useState(doctor?.years_experience?.toString() ?? "");
  const [fee, setFee] = useState(doctor?.consultation_fee?.toString() ?? "");
  const [room, setRoom] = useState(doctor?.room ?? "");
  const [bio, setBio] = useState(doctor?.bio ?? "");
  const [languages, setLanguages] = useState<string[]>(doctor?.languages ?? []);
  const [conditions, setConditions] = useState<string[]>(doctor?.conditions_treated ?? []);
  const [modes, setModes] = useState<string[]>(doctor?.consultation_modes ?? []);
  const [active, setActive] = useState(doctor?.is_active ?? true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const y = years.trim() ? Number(years) : null;
    const f = fee.trim() ? Number(fee) : null;
    if (y !== null && (!Number.isInteger(y) || y < 0 || y > 70)) return setError("Years of experience must be a whole number from 0 to 70.");
    if (f !== null && (!Number.isInteger(f) || f < 0)) return setError("Consultation fee must be a whole number of rupees.");
    if (!deptId) return setError("Choose a department.");
    const body = {
      department_id: deptId,
      full_name: name.trim(),
      specialisation: spec.trim(),
      is_active: active,
      qualifications: quals.trim() || null,
      bio: bio.trim() || null,
      years_experience: y,
      consultation_fee: f,
      room: room.trim() || null,
      languages,
      conditions_treated: conditions,
      consultation_modes: modes,
    };
    setBusy(true);
    setError(null);
    try {
      const saved = doctor ? await api.admin.doctors.update(doctor.id, body) : await api.admin.doctors.create({ doctor_code: code.trim(), ...body } as DoctorCreateInput);
      onSaved(saved);
    } catch (err) {
      setError(errorText(err, "Could not save the doctor."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      {!doctor && (
        <Field id="doc-code" label="Doctor code" required hint="Unique, at least 3 characters.">
          <Input value={code} onChange={(e) => setCode(e.target.value)} required minLength={3} maxLength={32} />
        </Field>
      )}
      <Field id="doc-name" label="Full name" required>
        <Input value={name} onChange={(e) => setName(e.target.value)} required minLength={2} maxLength={150} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field id="doc-dept" label="Department" required>
          <Select value={deptId} onChange={(e) => setDeptId(e.target.value)}>
            <option value="">Select</option>
            {departments.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field id="doc-spec" label="Specialisation" required>
          <Input value={spec} onChange={(e) => setSpec(e.target.value)} required minLength={2} maxLength={120} />
        </Field>
      </div>
      <Field id="doc-quals" label="Qualifications">
        <Input value={quals} onChange={(e) => setQuals(e.target.value)} maxLength={255} placeholder="MBBS, MD (Medicine)" />
      </Field>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field id="doc-years" label="Years of experience">
          <Input inputMode="numeric" value={years} onChange={(e) => setYears(e.target.value)} />
        </Field>
        <Field id="doc-fee" label="Consultation fee (INR)">
          <Input inputMode="numeric" value={fee} onChange={(e) => setFee(e.target.value)} />
        </Field>
        <Field id="doc-room" label="Room">
          <Input value={room} onChange={(e) => setRoom(e.target.value)} maxLength={120} />
        </Field>
      </div>
      <Field id="doc-bio" label="Bio" hint="Two to four plain sentences, third person.">
        <Textarea value={bio} onChange={(e) => setBio(e.target.value)} rows={3} />
      </Field>
      <Field id="doc-lang" label="Languages">
        <ChipInput id="doc-lang" value={languages} onChange={setLanguages} label="Languages" placeholder="English, Hindi" />
      </Field>
      <Field id="doc-cond" label="Conditions treated" hint="Lower-case words patients use, for example knee pain.">
        <ChipInput id="doc-cond" value={conditions} onChange={setConditions} label="Conditions treated" placeholder="knee pain" />
      </Field>
      <div className="space-y-1.5">
        <span className="text-sm font-medium text-ink">Consultation modes</span>
        <ToggleChips label="Consultation modes" options={MODES} value={modes} onChange={setModes} />
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} />
        Active (visible to patients and bookable)
      </label>
      <ErrorAlert message={error} />
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onClose} disabled={busy}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy}>
          {doctor ? "Save profile" : "Create doctor"}
        </Button>
      </div>
    </form>
  );
}

function DoctorEditor({ doctor, departments, onSaved, onClose }: { doctor: DoctorAdminRead | null; departments: DepartmentAdminRead[]; onSaved: (d: DoctorAdminRead) => void; onClose: () => void }) {
  const [tab, setTab] = useState<"profile" | "availability">("profile");
  const [current, setCurrent] = useState(doctor);
  return (
    <div className="space-y-4">
      {current && (
        <div role="tablist" aria-label="Doctor sections" className="flex gap-1 border-b border-line">
          {(["profile", "availability"] as const).map((t) => (
            <button
              key={t}
              role="tab"
              type="button"
              aria-selected={tab === t}
              onClick={() => setTab(t)}
              className={cn("-mb-px h-10 cursor-pointer border-b-2 px-3 text-sm font-semibold", tab === t ? "border-brand-700 text-brand-800" : "border-transparent text-ink-3 hover:text-ink")}
            >
              {t === "profile" ? "Profile" : "Availability"}
            </button>
          ))}
        </div>
      )}
      {tab === "profile" || !current ? (
        <ProfileForm
          doctor={current}
          departments={departments}
          onClose={onClose}
          onSaved={(d) => {
            setCurrent(d);
            onSaved(d);
            if (!doctor) setTab("availability");
            else onClose();
          }}
        />
      ) : (
        <AvailabilityEditor doctorId={current.id} />
      )}
    </div>
  );
}

export function DoctorsTab() {
  const [q, setQ] = useState("");
  const [deptFilter, setDeptFilter] = useState("");
  const [activeFilter, setActiveFilter] = useState("");
  const [editing, setEditing] = useState<DoctorAdminRead | "new" | null>(null);
  const depts = useLoad(() => api.admin.departments.list(), [], "Could not load departments.");
  const { data, loading, error, reload } = useLoad(
    () => api.admin.doctors.list({ q: q.trim() || undefined, departmentId: deptFilter || undefined, isActive: activeFilter === "" ? undefined : activeFilter === "true" }),
    [q, deptFilter, activeFilter],
    "Could not load doctors."
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <Field id="doc-q" label="Search" className="min-w-[12rem] flex-1">
          <Input placeholder="Name or specialisation" value={q} onChange={(e) => setQ(e.target.value)} />
        </Field>
        <Field id="doc-dept-filter" label="Department">
          <Select value={deptFilter} onChange={(e) => setDeptFilter(e.target.value)}>
            <option value="">All</option>
            {(depts.data ?? []).map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field id="doc-active-filter" label="Status">
          <Select value={activeFilter} onChange={(e) => setActiveFilter(e.target.value)}>
            <option value="">All</option>
            <option value="true">Active</option>
            <option value="false">Inactive</option>
          </Select>
        </Field>
        <Button className="gap-1.5" onClick={() => setEditing("new")}>
          <Plus className="h-4 w-4" aria-hidden="true" />
          New doctor
        </Button>
      </div>
      <ErrorAlert message={error} />
      {loading && !data ? (
        <ListSkeleton rows={5} label="Loading doctors" />
      ) : (data ?? []).length === 0 && !error ? (
        <EmptyState title="No doctors match" description="Change the filters or add a doctor." />
      ) : (
        <DataTable caption="Doctors">
          <thead>
            <tr>
              <th scope="col">Doctor</th>
              <th scope="col">Department</th>
              <th scope="col">Modes</th>
              <th scope="col" className="num">Fee</th>
              <th scope="col">Status</th>
              <th scope="col">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {(data ?? []).map((d) => (
              <tr key={d.id}>
                <td>
                  <div className="font-medium">{d.full_name}</div>
                  <div className="text-caption text-ink-3">{d.specialisation} · {d.doctor_code}</div>
                </td>
                <td>{d.department_name ?? "-"}</td>
                <td>{(d.consultation_modes ?? []).map((m) => MODES.find((x) => x.value === m)?.label ?? m).join(", ") || "-"}</td>
                <td className="num">{d.consultation_fee != null ? inr(d.consultation_fee) : "-"}</td>
                <td>{d.is_active ? <Badge variant="success">Active</Badge> : <Badge variant="secondary">Inactive</Badge>}</td>
                <td className="text-right">
                  <Button size="sm" variant="outline" onClick={() => setEditing(d)}>
                    Edit<span className="sr-only"> {d.full_name}</span>
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      )}
      <Modal open={editing !== null} onClose={() => setEditing(null)} side="right" size="lg" title={editing === "new" ? "New doctor" : "Edit doctor"} description={editing && editing !== "new" ? editing.full_name : undefined}>
        {editing !== null && (
          <DoctorEditor
            key={editing === "new" ? "new" : editing.id}
            doctor={editing === "new" ? null : editing}
            departments={depts.data ?? []}
            onSaved={() => void reload()}
            onClose={() => setEditing(null)}
          />
        )}
      </Modal>
    </div>
  );
}
