import { CalendarPlus, CalendarX, RefreshCw, XCircle } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import { ApiError, api } from "@/api/client";
import {
  EmptyState,
  ErrorAlert,
  ListSkeleton,
  SuccessAlert,
} from "@/components/common/FeedbackStates";
import { PageHeader } from "@/components/common/PageHeader";
import { PersonAvatar } from "@/components/common/PersonAvatar";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button, ButtonLink } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  formatHospitalDateTime,
  formatHospitalTime,
  hospitalToday,
  parseInstant,
} from "@/lib/hospitalTime";
import { cn } from "@/lib/utils";
import type { AppointmentRead, AvailableSlotRead, DoctorRead } from "@/types/api";

type Tab = "upcoming" | "past";
const OPEN_STATUSES = ["pending", "confirmed", "checked_in"];

function DateBlock({ iso }: { iso: string }) {
  const d = parseInstant(iso);
  const f = (o: Intl.DateTimeFormatOptions) =>
    d ? new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", ...o }).format(d) : "";
  return (
    <div className="flex h-16 w-14 shrink-0 flex-col items-center justify-center rounded-xl bg-brand-50 text-brand-900" aria-hidden="true">
      <span className="text-xs font-semibold uppercase">{f({ month: "short" })}</span>
      <span className="text-xl font-bold leading-none">{f({ day: "numeric" })}</span>
      <span className="text-[11px] text-brand-800">{f({ weekday: "short" })}</span>
    </div>
  );
}

export function AppointmentHistoryPage() {
  const [appointments, setAppointments] = useState<AppointmentRead[]>([]);
  const [doctors, setDoctors] = useState<Record<string, DoctorRead>>({});
  const [tab, setTab] = useState<Tab>("upcoming");
  const [rescheduleId, setRescheduleId] = useState<string | null>(null);
  const [cancelId, setCancelId] = useState<string | null>(null);
  const [rescheduleDate, setRescheduleDate] = useState(hospitalToday(1));
  const [openSlots, setOpenSlots] = useState<AvailableSlotRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [appts, docs] = await Promise.all([api.appointments.list(), api.doctors.list()]);
      setAppointments(appts);
      const map: Record<string, DoctorRead> = {};
      for (const d of docs) map[d.id] = d;
      setDoctors(map);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load appointments.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!rescheduleId || !rescheduleDate) {
      setOpenSlots([]);
      return;
    }
    const appt = appointments.find((a) => a.id === rescheduleId);
    if (!appt) return;
    api.appointments
      .slots({ targetDate: rescheduleDate, doctorId: appt.doctor_id })
      .then(setOpenSlots)
      .catch(() => setOpenSlots([]));
  }, [rescheduleId, rescheduleDate, appointments]);

  const handleCancel = async (id: string) => {
    setBusyId(id);
    setError(null);
    setSuccess(null);
    try {
      await api.appointments.cancel(id);
      setCancelId(null);
      setSuccess("Appointment cancelled.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not cancel appointment.");
    } finally {
      setBusyId(null);
    }
  };

  const handleReschedule = async (id: string, slot: AvailableSlotRead) => {
    setBusyId(id);
    setError(null);
    setSuccess(null);
    try {
      await api.appointments.reschedule(id, { new_scheduled_at: slot.scheduled_at });
      setRescheduleId(null);
      setSuccess(`Rescheduled to ${formatHospitalDateTime(slot.scheduled_at)}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reschedule appointment.");
    } finally {
      setBusyId(null);
    }
  };

  const { upcoming, past } = useMemo(() => {
    const byTime = (a: AppointmentRead, b: AppointmentRead) => a.scheduled_at.localeCompare(b.scheduled_at);
    return {
      upcoming: appointments.filter((a) => OPEN_STATUSES.includes(a.status)).sort(byTime),
      past: appointments.filter((a) => !OPEN_STATUSES.includes(a.status)).sort((a, b) => byTime(b, a)),
    };
  }, [appointments]);
  const shown = tab === "upcoming" ? upcoming : past;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Appointments"
        description="See what is coming up, reschedule, or cancel."
        actions={
          <ButtonLink to="/patient/appointments/book">
            <CalendarPlus className="h-4 w-4" aria-hidden="true" /> Book an appointment
          </ButtonLink>
        }
      />

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      {loading ? (
        <ListSkeleton rows={3} label="Loading appointments" />
      ) : (
        <>
          <div role="group" aria-label="Show appointments" className="inline-flex rounded-lg bg-slate-100 p-1">
            {([
              ["upcoming", "Upcoming", upcoming.length],
              ["past", "Past and cancelled", past.length],
            ] as const).map(([key, label, count]) => (
              <button
                key={key}
                type="button"
                aria-pressed={tab === key}
                onClick={() => setTab(key)}
                className={cn(
                  "h-9 cursor-pointer rounded-md px-4 text-sm font-semibold transition-colors",
                  tab === key ? "bg-surface text-brand-800 shadow-e1" : "text-ink-2 hover:text-ink"
                )}
              >
                {label} <span className="ml-1 tabular-nums text-ink-3">{count}</span>
              </button>
            ))}
          </div>

          {shown.length === 0 ? (
            <EmptyState
              icon={CalendarX}
              title={tab === "upcoming" ? "No upcoming appointments" : "Nothing here yet"}
              description={
                tab === "upcoming"
                  ? "Browse doctors and book your next visit."
                  : "Past and cancelled appointments will appear here."
              }
              action={
                tab === "upcoming" ? (
                  <ButtonLink to="/patient/appointments/book">Book an appointment</ButtonLink>
                ) : undefined
              }
            />
          ) : (
            <ul className="space-y-3">
              {shown.map((appt) => {
                const doc = doctors[appt.doctor_id];
                const canModify = appt.status === "confirmed" || appt.status === "pending";
                const isRescheduling = rescheduleId === appt.id;
                const isCancelling = cancelId === appt.id;
                const name = doc?.full_name ?? "Your doctor";
                return (
                  <li key={appt.id} className="rounded-xl border border-line bg-surface p-4 sm:p-5">
                    <div className="flex flex-wrap items-start gap-4">
                      <DateBlock iso={appt.scheduled_at} />
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                          <span className="flex items-center gap-2 font-semibold text-ink">
                            <PersonAvatar name={name} size="sm" /> {name}
                          </span>
                          <StatusBadge status={appt.status} />
                        </div>
                        {doc?.specialisation && <div className="text-sm text-ink-3">{doc.specialisation}</div>}
                        <div className="text-sm font-medium text-ink-2">
                          {formatHospitalDateTime(appt.scheduled_at)} · {appt.duration_minutes} min
                        </div>
                        {appt.reason_for_visit && (
                          <div className="text-sm text-ink-3">Reason: {appt.reason_for_visit}</div>
                        )}
                      </div>
                      {canModify && (
                        <div className="flex flex-wrap gap-2">
                          <Button
                            size="sm"
                            variant={isRescheduling ? "secondary" : "outline"}
                            aria-expanded={isRescheduling}
                            onClick={() => {
                              setCancelId(null);
                              setRescheduleId(isRescheduling ? null : appt.id);
                            }}
                          >
                            <RefreshCw className="h-4 w-4" aria-hidden="true" />
                            {isRescheduling ? "Close" : "Reschedule"}
                          </Button>
                          {isCancelling ? (
                            <>
                              <Button
                                size="sm"
                                variant="destructive"
                                disabled={busyId === appt.id}
                                onClick={() => void handleCancel(appt.id)}
                              >
                                {busyId === appt.id ? "Cancelling..." : "Yes, cancel"}
                              </Button>
                              <Button size="sm" variant="ghost" onClick={() => setCancelId(null)}>
                                Keep it
                              </Button>
                            </>
                          ) : (
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={busyId === appt.id}
                              onClick={() => {
                                setRescheduleId(null);
                                setCancelId(appt.id);
                              }}
                            >
                              <XCircle className="h-4 w-4" aria-hidden="true" /> Cancel
                            </Button>
                          )}
                        </div>
                      )}
                    </div>

                    {isRescheduling && (
                      <div className="mt-4 space-y-3 rounded-lg bg-surface-2 p-4">
                        <div className="flex flex-wrap items-center gap-3">
                          <label htmlFor={`resched-${appt.id}`} className="text-sm font-semibold text-ink-2">
                            Choose a new date
                          </label>
                          <Input
                            id={`resched-${appt.id}`}
                            type="date"
                            min={hospitalToday()}
                            value={rescheduleDate}
                            onChange={(e) => e.target.value && setRescheduleDate(e.target.value)}
                            className="h-9 w-44"
                          />
                        </div>
                        {openSlots.length === 0 ? (
                          <p className="text-sm text-ink-3">No free times on that date.</p>
                        ) : (
                          <ul className="flex flex-wrap gap-2" aria-label="Available times">
                            {openSlots.map((slot) => (
                              <li key={slot.scheduled_at}>
                                <Button
                                  size="sm"
                                  variant="outline"
                                  disabled={busyId === appt.id}
                                  onClick={() => void handleReschedule(appt.id, slot)}
                                >
                                  {formatHospitalTime(slot.scheduled_at)}
                                </Button>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </>
      )}
    </div>
  );
}
