import { CalendarCheck, CalendarX, Check, Stethoscope } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { ApiError, api } from "@/api/client";
import { DoctorSummary } from "@/components/common/DoctorCard";
import {
  EmptyState,
  ErrorAlert,
  ListSkeleton,
  SuccessAlert,
} from "@/components/common/FeedbackStates";
import { PageHeader } from "@/components/common/PageHeader";
import { Field } from "@/components/common/Field";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  dateOnlyParts,
  formatDateOnly,
  formatHospitalDateTime,
  formatHospitalTime,
  hospitalToday,
} from "@/lib/hospitalTime";
import { cn } from "@/lib/utils";
import type {
  AvailableSlotRead,
  DepartmentRead,
  DoctorRead,
  PatientJourneyRead,
} from "@/types/api";

const DAY_STRIP = 7;

function StepHeading({ n, title, hint }: { n: number; title: string; hint?: string }) {
  return (
    <div className="mb-3 flex items-baseline gap-3">
      <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-brand-700 text-xs font-bold text-white" aria-hidden="true">
        {n}
      </span>
      <h2 className="text-heading text-ink">{title}</h2>
      {hint && <span className="text-sm text-ink-3">{hint}</span>}
    </div>
  );
}

export function BookAppointmentPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const [departments, setDepartments] = useState<DepartmentRead[]>([]);
  const [doctors, setDoctors] = useState<DoctorRead[]>([]);
  const [departmentId, setDepartmentId] = useState("");
  const [doctorId, setDoctorId] = useState(searchParams.get("doctorId") || "");
  const [targetDate, setTargetDate] = useState(hospitalToday(1));
  const [reason, setReason] = useState("");
  const [slots, setSlots] = useState<AvailableSlotRead[]>([]);
  const [selected, setSelected] = useState<AvailableSlotRead | null>(null);
  const [journey, setJourney] = useState<PatientJourneyRead | null>(null);
  const [loadingMeta, setLoadingMeta] = useState(true);
  const [loadingSlots, setLoadingSlots] = useState(false);
  const [booking, setBooking] = useState(false);
  const [booked, setBooked] = useState(false);
  const summaryRef = useRef<HTMLElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.departments.list(), api.doctors.list(), api.journeys.current().catch(() => null)])
      .then(([depts, docs, curJourney]) => {
        setDepartments(depts);
        setDoctors(docs);
        setJourney(curJourney);
        // A doctor chosen elsewhere (directory link) also selects their department.
        const pre = docs.find((d) => d.id === searchParams.get("doctorId"));
        if (pre) setDepartmentId(pre.department_id);
      })
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Could not load doctors."))
      .finally(() => setLoadingMeta(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const loadSlots = useCallback(async () => {
    if (!targetDate) return;
    setLoadingSlots(true);
    setError(null);
    try {
      const result = await api.appointments.slots({
        targetDate,
        doctorId: doctorId || undefined,
        departmentId: departmentId || undefined,
      });
      setSlots(result);
      setSelected((cur) =>
        cur && result.some((s) => s.doctor_id === cur.doctor_id && s.scheduled_at === cur.scheduled_at) ? cur : null
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load available slots.");
    } finally {
      setLoadingSlots(false);
    }
  }, [targetDate, doctorId, departmentId]);

  useEffect(() => {
    void loadSlots();
  }, [loadSlots]);

  const handleBook = async () => {
    if (!selected) return;
    setError(null);
    setSuccess(null);
    setBooking(true);
    try {
      let activeJourney = journey;
      if (!activeJourney) {
        activeJourney = await api.journeys.create({ preferred_language: "en" });
        setJourney(activeJourney);
      }
      await api.appointments.book({
        doctor_id: selected.doctor_id,
        journey_id: activeJourney.id,
        scheduled_at: selected.scheduled_at,
        duration_minutes: selected.duration_minutes,
        reason_for_visit: reason.trim() || undefined,
      });
      setBooked(true);
      setSuccess(
        `Appointment confirmed with ${selected.doctor_name} on ${formatHospitalDateTime(selected.scheduled_at)}.`
      );
      setSelected(null);
      await loadSlots();
      setTimeout(() => navigate("/patient/appointments"), 1400);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Booking failed.");
    } finally {
      setBooking(false);
    }
  };

  const deptMap = useMemo(() => new Map(departments.map((d) => [d.id, d])), [departments]);
  const visibleDoctors = doctors.filter((d) => !departmentId || d.department_id === departmentId);
  const selectedDoctor = doctors.find((d) => d.id === selected?.doctor_id);
  const days = Array.from({ length: DAY_STRIP }, (_, i) => hospitalToday(i));

  const slotsByDoctor = useMemo(() => {
    const map = new Map<string, { name: string; items: AvailableSlotRead[] }>();
    for (const s of slots) {
      const entry = map.get(s.doctor_id) ?? { name: s.doctor_name, items: [] };
      entry.items.push(s);
      map.set(s.doctor_id, entry);
    }
    return [...map.entries()];
  }, [slots]);

  return (
    <div className="space-y-8">
      <PageHeader
        title="Book an appointment"
        description="Choose a department and doctor, pick a day, then select a time."
      />

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      <div className="grid gap-8 xl:grid-cols-[minmax(0,1fr)_20rem] xl:items-start">
        <div className="space-y-8">
          <section aria-labelledby="step-dept">
            <StepHeading n={1} title="Department" />
            <div id="step-dept" role="group" aria-label="Department" className="flex flex-wrap gap-2">
              {[{ id: "", name: "All departments" }, ...departments].map((d) => (
                <button
                  key={d.id || "all"}
                  type="button"
                  aria-pressed={departmentId === d.id}
                  onClick={() => {
                    setDepartmentId(d.id);
                    setDoctorId("");
                  }}
                  className={cn(
                    "h-10 cursor-pointer rounded-full border px-4 text-sm font-medium transition-colors",
                    departmentId === d.id
                      ? "border-brand-700 bg-brand-700 text-white"
                      : "border-line-strong bg-surface text-ink-2 hover:border-brand-300 hover:bg-brand-50"
                  )}
                >
                  {d.name}
                </button>
              ))}
            </div>
          </section>

          <section aria-labelledby="step-doctor">
            <StepHeading n={2} title="Doctor" hint="Optional: leave on any to see every free time." />
            {loadingMeta ? (
              <ListSkeleton rows={2} label="Loading doctors" />
            ) : (
              <div id="step-doctor" role="group" aria-label="Doctor" className="grid gap-3 md:grid-cols-2 xl:grid-cols-1 2xl:grid-cols-2">
                <button
                  type="button"
                  aria-pressed={doctorId === ""}
                  onClick={() => setDoctorId("")}
                  className={cn(
                    "flex min-h-[5.5rem] cursor-pointer items-center gap-3 rounded-xl border p-4 text-left transition-colors",
                    doctorId === ""
                      ? "border-brand-700 bg-brand-50 ring-1 ring-brand-700"
                      : "border-line bg-surface hover:border-brand-300"
                  )}
                >
                  <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-brand-100 text-brand-800">
                    <Stethoscope className="h-6 w-6" aria-hidden="true" />
                  </span>
                  <span>
                    <span className="block font-semibold text-ink">Any available doctor</span>
                    <span className="block text-sm text-ink-3">Show the earliest times</span>
                  </span>
                </button>
                {visibleDoctors.map((d) => (
                  <button
                    key={d.id}
                    type="button"
                    aria-pressed={doctorId === d.id}
                    onClick={() => setDoctorId(d.id)}
                    className={cn(
                      "cursor-pointer rounded-xl border p-4 text-left transition-colors",
                      doctorId === d.id
                        ? "border-brand-700 bg-brand-50 ring-1 ring-brand-700"
                        : "border-line bg-surface hover:border-brand-300"
                    )}
                  >
                    <DoctorSummary doctor={d} department={deptMap.get(d.department_id)} compact />
                  </button>
                ))}
              </div>
            )}
          </section>

          <section aria-labelledby="step-date">
            <StepHeading n={3} title="Day" />
            <div id="step-date" role="group" aria-label="Day" className="flex flex-wrap items-end gap-2">
              {days.map((d) => {
                const p = dateOnlyParts(d);
                const on = targetDate === d;
                return (
                  <button
                    key={d}
                    type="button"
                    aria-pressed={on}
                    aria-label={formatDateOnly(d)}
                    onClick={() => setTargetDate(d)}
                    className={cn(
                      "flex h-16 w-14 cursor-pointer flex-col items-center justify-center rounded-xl border text-center transition-colors",
                      on
                        ? "border-brand-700 bg-brand-700 text-white"
                        : "border-line-strong bg-surface text-ink-2 hover:border-brand-300 hover:bg-brand-50"
                    )}
                  >
                    <span className="text-xs font-medium">{p.weekday}</span>
                    <span className="text-lg font-semibold leading-tight">{p.day}</span>
                    <span className="text-[11px] leading-none">{p.month}</span>
                  </button>
                );
              })}
              <Field id="book-date" label="Another date" className="w-44">
                <Input
                  type="date"
                  min={hospitalToday()}
                  value={targetDate}
                  onChange={(e) => e.target.value && setTargetDate(e.target.value)}
                />
              </Field>
            </div>
          </section>

          <section aria-labelledby="step-time">
            <StepHeading n={4} title="Time" hint={formatDateOnly(targetDate)} />
            <div id="step-time">
              {loadingSlots ? (
                <ListSkeleton rows={2} label="Checking available times" />
              ) : slots.length === 0 ? (
                <EmptyState
                  icon={CalendarX}
                  title="No open times on this day"
                  description="Try another day, or choose a different doctor or department."
                />
              ) : (
                <div className="space-y-5">
                  {slotsByDoctor.map(([id, group]) => (
                    <div key={id}>
                      {slotsByDoctor.length > 1 && (
                        <div className="mb-2 text-sm font-semibold text-ink-2">{group.name}</div>
                      )}
                      <ul className="grid grid-cols-3 gap-2 sm:grid-cols-4 md:grid-cols-5" aria-label={`Times with ${group.name}`}>
                        {group.items.map((s) => {
                          const on = selected?.doctor_id === s.doctor_id && selected.scheduled_at === s.scheduled_at;
                          return (
                            <li key={`${s.doctor_id}-${s.scheduled_at}`}>
                              <button
                                type="button"
                                aria-pressed={on}
                                onClick={() => {
                                  setSelected(s);
                                  // Below xl the summary sits under the times: bring it into view.
                                  if (!window.matchMedia?.("(min-width: 1280px)").matches) {
                                    setTimeout(() => summaryRef.current?.scrollIntoView?.({ behavior: "smooth", block: "nearest" }), 50);
                                  }
                                }}
                                className={cn(
                                  "h-11 w-full cursor-pointer rounded-lg border text-sm font-semibold tabular-nums transition-colors",
                                  on
                                    ? "border-brand-700 bg-brand-700 text-white"
                                    : "border-line-strong bg-surface text-ink hover:border-brand-500 hover:bg-brand-50"
                                )}
                              >
                                {formatHospitalTime(s.scheduled_at)}
                              </button>
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>
        </div>

        <aside
          ref={summaryRef}
          aria-label="Booking summary"
          className="rounded-xl border border-line bg-surface p-5 xl:sticky xl:top-6"
        >
          <h2 className="text-heading text-ink">Your appointment</h2>
          {selected ? (
            <div className="mt-4 space-y-4">
              {selectedDoctor ? (
                <DoctorSummary doctor={selectedDoctor} department={deptMap.get(selectedDoctor.department_id)} compact />
              ) : (
                <div className="font-semibold text-ink">{selected.doctor_name}</div>
              )}
              <dl className="space-y-1 rounded-lg bg-brand-50 p-3 text-sm">
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-3">When</dt>
                  <dd className="text-right font-semibold text-ink">{formatHospitalDateTime(selected.scheduled_at)}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-3">Length</dt>
                  <dd className="font-semibold text-ink">{selected.duration_minutes} min</dd>
                </div>
              </dl>
              <Field id="book-reason" label="Reason for visit" hint="Optional. Helps the doctor prepare.">
                <Input
                  placeholder="For example, routine checkup"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              </Field>
              <Button size="lg" className="w-full" disabled={booking || booked} onClick={() => void handleBook()}>
                <Check className="h-4 w-4" aria-hidden="true" />
                {booking ? "Booking..." : "Confirm booking"}
              </Button>
            </div>
          ) : (
            <p className="mt-3 flex items-start gap-2 text-sm text-ink-3">
              <CalendarCheck className="mt-0.5 h-4 w-4 shrink-0 text-brand-700" aria-hidden="true" />
              Pick a time to see your booking summary here.
            </p>
          )}
        </aside>
      </div>
    </div>
  );
}
