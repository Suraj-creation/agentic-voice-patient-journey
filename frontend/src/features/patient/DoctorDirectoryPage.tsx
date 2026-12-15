import { CalendarPlus, Clock, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { ApiError, api } from "@/api/client";
import { DoctorCard } from "@/components/common/DoctorCard";
import { EmptyState, ErrorAlert, ListSkeleton } from "@/components/common/FeedbackStates";
import { PageHeader } from "@/components/common/PageHeader";
import { Button, ButtonLink } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { DepartmentRead, DoctorAvailabilityRead, DoctorRead } from "@/types/api";

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export function DoctorDirectoryPage() {
  const [departments, setDepartments] = useState<DepartmentRead[]>([]);
  const [doctors, setDoctors] = useState<DoctorRead[]>([]);
  const [selectedDept, setSelectedDept] = useState("");
  const [query, setQuery] = useState("");
  const [availabilityMap, setAvailabilityMap] = useState<Record<string, DoctorAvailabilityRead[]>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    Promise.all([
      api.departments.list(),
      api.doctors.list(selectedDept ? { departmentId: selectedDept } : undefined),
    ])
      .then(([depts, docs]) => {
        setDepartments(depts);
        setDoctors(docs);
      })
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Failed to load directory."))
      .finally(() => setLoading(false));
  }, [selectedDept]);

  const loadAvailability = async (doctorId: string) => {
    try {
      const windows = await api.doctors.availability(doctorId);
      setAvailabilityMap((prev) => ({ ...prev, [doctorId]: windows }));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load availability.");
    }
  };

  const deptMap = new Map(departments.map((d) => [d.id, d]));
  const q = query.trim().toLowerCase();
  const visible = useMemo(
    () =>
      doctors.filter((d) => {
        if (!q) return true;
        const hay = [d.full_name, d.specialisation, ...(d.conditions_treated ?? []), deptMap.get(d.department_id)?.name ?? ""]
          .join(" ")
          .toLowerCase();
        return hay.includes(q);
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [doctors, q, departments]
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Doctors & departments"
        description="Find the right specialist, see their clinic hours and book a slot."
      />

      <div className="space-y-3">
        <div className="relative max-w-md">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-3" aria-hidden="true" />
          <Input
            type="search"
            aria-label="Search doctors"
            placeholder="Search by name, specialty or condition"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="pl-9"
          />
        </div>
        <div role="group" aria-label="Filter by department" className="flex flex-wrap gap-2">
          {[{ id: "", name: "All departments" }, ...departments].map((d) => (
            <button
              key={d.id || "all"}
              type="button"
              aria-pressed={selectedDept === d.id}
              onClick={() => setSelectedDept(d.id)}
              className={`h-9 cursor-pointer rounded-full border px-4 text-sm font-medium transition-colors ${
                selectedDept === d.id
                  ? "border-brand-700 bg-brand-700 text-white"
                  : "border-line-strong bg-surface text-ink-2 hover:border-brand-300 hover:bg-brand-50"
              }`}
            >
              {d.name}
            </button>
          ))}
        </div>
      </div>

      <ErrorAlert message={error} />

      {loading ? (
        <ListSkeleton rows={4} label="Loading doctors" />
      ) : visible.length === 0 ? (
        <EmptyState
          icon={Search}
          title="No doctors found"
          description="Try a different name or condition, or choose another department."
        />
      ) : (
        <>
          <p className="text-sm text-ink-3" aria-live="polite">
            {visible.length} {visible.length === 1 ? "doctor" : "doctors"}
          </p>
          <div className="grid gap-4 md:grid-cols-2">
            {visible.map((doc) => {
              const windows = availabilityMap[doc.id];
              return (
                <DoctorCard key={doc.id} doctor={doc} department={deptMap.get(doc.department_id)}>
                  {windows && (
                    <div className="w-full rounded-lg bg-surface-2 p-3 text-sm">
                      <div className="mb-1 font-semibold text-ink">Weekly clinic hours</div>
                      {windows.length === 0 ? (
                        <p className="text-ink-3">No clinic hours have been set yet.</p>
                      ) : (
                        <ul className="space-y-0.5">
                          {windows.map((w) => (
                            <li key={w.id} className="flex justify-between gap-3 text-ink-2">
                              <span>{WEEKDAYS[w.day_of_week] ?? `Day ${w.day_of_week}`}</span>
                              <span className="tabular-nums">
                                {w.start_time.slice(0, 5)} – {w.end_time.slice(0, 5)}
                              </span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  )}
                  <Button size="sm" variant="outline" onClick={() => loadAvailability(doc.id)}>
                    <Clock className="h-4 w-4" aria-hidden="true" /> View availability
                  </Button>
                  <ButtonLink size="sm" to={`/patient/appointments/book?doctorId=${doc.id}`}>
                    <CalendarPlus className="h-4 w-4" aria-hidden="true" /> Book a slot
                  </ButtonLink>
                </DoctorCard>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
