import { Search } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "@/api/client";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/context/AuthContext";

export interface PickedPatient {
  id: string;
  name: string;
  code: string;
}

/**
 * Find a patient by name or code. Admin uses /admin/patients, receptionist/nurse/doctor the
 * staff patient search. Billing, pharmacy and lab have no patient search, so they pick from
 * `known` (patients already seen in their own lists).
 */
export function PatientPicker({
  value,
  onChange,
  known = [],
}: {
  value: PickedPatient | null;
  onChange: (p: PickedPatient | null) => void;
  known?: PickedPatient[];
}) {
  const { user } = useAuth();
  const canSearch = user?.role !== "pharmacist" && user?.role !== "lab_technician" && user?.role !== "billing";
  const [q, setQ] = useState("");
  const [results, setResults] = useState<PickedPatient[]>([]);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!canSearch || value) return;
    let live = true;
    const t = setTimeout(async () => {
      setBusy(true);
      setFailed(false);
      try {
        const rows =
          user?.role === "admin"
            ? (await api.admin.patients(q.trim() || undefined, 20)).map((p) => ({
                id: p.id,
                name: `${p.first_name} ${p.last_name}`,
                code: p.patient_code,
              }))
            : (await api.patients.search(q.trim() || undefined)).slice(0, 20).map((p) => ({
                id: p.id,
                name: `${p.first_name} ${p.last_name}`,
                code: p.patient_code,
              }));
        if (live) setResults(rows);
      } catch {
        if (live) setFailed(true);
      } finally {
        if (live) setBusy(false);
      }
    }, 250);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [q, canSearch, user?.role, value]);

  if (value) {
    return (
      <div className="flex items-center justify-between gap-3 rounded-md border border-line bg-surface-2 px-3 py-2 text-sm">
        <span className="min-w-0 truncate">
          <span className="font-medium text-ink">{value.name}</span>{" "}
          <span className="text-ink-3">{value.code}</span>
        </span>
        <button type="button" className="shrink-0 text-brand-800 underline" onClick={() => onChange(null)}>
          Change
        </button>
      </div>
    );
  }

  const needle = q.trim().toLowerCase();
  const list = canSearch
    ? results
    : known.filter((p) => !needle || p.name.toLowerCase().includes(needle) || p.code.toLowerCase().includes(needle));

  return (
    <div className="space-y-2">
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-ink-3" aria-hidden="true" />
        <Input
          aria-label="Search patients"
          className="pl-9"
          placeholder={canSearch ? "Search by name or patient code" : "Filter patients you have worked with"}
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </div>
      <ul className="max-h-48 divide-y divide-line overflow-y-auto rounded-md border border-line" aria-label="Matching patients">
        {list.map((p) => (
          <li key={p.id}>
            <button
              type="button"
              className="flex w-full cursor-pointer items-center justify-between gap-3 px-3 py-2 text-left text-sm hover:bg-brand-50"
              onClick={() => onChange(p)}
            >
              <span className="truncate font-medium text-ink">{p.name}</span>
              <span className="shrink-0 text-ink-3">{p.code}</span>
            </button>
          </li>
        ))}
        {list.length === 0 && (
          <li className="px-3 py-3 text-sm text-ink-3">
            {busy ? "Searching..." : failed ? "Search failed. Try again." : canSearch ? "No patients match." : "No known patients yet."}
          </li>
        )}
      </ul>
    </div>
  );
}
