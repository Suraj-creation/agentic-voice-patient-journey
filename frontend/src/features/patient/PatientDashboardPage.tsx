import {
  ArrowRight,
  Bell,
  Bot,
  CalendarPlus,
  ClipboardCheck,
  Stethoscope,
  Ticket,
  UserCog,
  UserPlus,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, api } from "@/api/client";
import { EmptyState, ErrorAlert, LoadingState } from "@/components/common/FeedbackStates";
import { PageHeader } from "@/components/common/PageHeader";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button, ButtonLink } from "@/components/ui/button";
import { useAuth } from "@/context/AuthContext";
import { CareSummary } from "@/features/patient/CareSummary";
import { humanize } from "@/lib/format";
import {
  formatDateOnly,
  formatHospitalDateLong,
  formatHospitalDate,
  formatHospitalDateTimeShort,
  formatHospitalTime,
} from "@/lib/hospitalTime";
import { cn } from "@/lib/utils";
import type {
  AppointmentRead,
  DoctorRead,
  FollowUpRead,
  JourneyStage,
  NotificationRead,
  PatientJourneyRead,
  PatientRead,
  QueuePositionRead,
  RegistrationRead,
} from "@/types/api";

const STAGES: Array<{ key: JourneyStage; label: string }> = [
  { key: "ENQUIRY", label: "Enquiry" },
  { key: "APPOINTMENT", label: "Appointment" },
  { key: "REGISTRATION", label: "Registration" },
  { key: "VISIT", label: "Visit" },
  { key: "DISCHARGE", label: "Discharge" },
  { key: "FOLLOW_UP", label: "Follow-up" },
  { key: "COMPLETED", label: "Completed" },
];

const QUICK_ACTIONS = [
  { to: "/patient/appointments/book", label: "Book an appointment", icon: CalendarPlus },
  { to: "/patient/assistant", label: "Ask the Care Assistant", icon: Bot },
  { to: "/patient/registration", label: "Pre-register", icon: ClipboardCheck },
  { to: "/patient/doctors", label: "Find a doctor", icon: Stethoscope },
  { to: "/patient/follow-ups", label: "Follow-ups", icon: Bell },
  { to: "/patient/profile", label: "My profile", icon: UserCog },
];

function JourneyProgress({ journey }: { journey: PatientJourneyRead }) {
  const current = STAGES.findIndex((s) => s.key === journey.current_stage);
  const done = journey.current_stage === "COMPLETED";
  return (
    <div>
      <ol className="flex gap-1.5" aria-label="Journey progress">
        {STAGES.map((s, i) => {
          const state = done || i < current ? "done" : i === current ? "current" : "todo";
          return (
            <li key={s.key} className="min-w-0 flex-1">
              <div
                className={cn(
                  "h-2 rounded-full",
                  state === "done" && "bg-brand-700",
                  state === "current" && "bg-brand-400",
                  state === "todo" && "bg-slate-200"
                )}
              />
              <span className="sr-only">
                {s.label}: {state === "done" ? "done" : state === "current" ? "current" : "upcoming"}
              </span>
            </li>
          );
        })}
      </ol>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-heading text-ink">{humanize(journey.current_stage)}</div>
          <div className="text-sm text-ink-3">
            Step {Math.max(current, 0) + 1} of {STAGES.length} · started {formatHospitalDate(journey.created_at)}
          </div>
        </div>
        <StatusBadge status={journey.status} />
      </div>
      {journey.status === "interrupted" && (
        <p className="mt-3 rounded-lg border border-warning-line bg-warning-soft p-3 text-sm text-warning-ink">
          Paused: {journey.interruption_reason || "Your journey is on hold"}. Resume it from the journey page.
        </p>
      )}
    </div>
  );
}

export function PatientDashboardPage() {
  const { user } = useAuth();
  const [patient, setPatient] = useState<PatientRead | null>(null);
  const [missingProfile, setMissingProfile] = useState(false);
  const [journey, setJourney] = useState<PatientJourneyRead | null>(null);
  const [appointments, setAppointments] = useState<AppointmentRead[]>([]);
  const [doctors, setDoctors] = useState<Record<string, DoctorRead>>({});
  const [registrations, setRegistrations] = useState<RegistrationRead[]>([]);
  const [queuePos, setQueuePos] = useState<QueuePositionRead | null>(null);
  const [followUps, setFollowUps] = useState<FollowUpRead[]>([]);
  const [notifications, setNotifications] = useState<NotificationRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError(null);
    setMissingProfile(false);
    try {
      const pt = await api.patients.me();
      setPatient(pt);

      const [jRes, apptsRes, regsRes, visitsRes, fuRes, notifRes, docsRes] = await Promise.allSettled([
        api.journeys.current(),
        api.appointments.list(),
        api.registrations.list(),
        api.visits.list(),
        api.followUps.list(),
        api.notifications.list(),
        api.doctors.list(),
      ]);

      setJourney(jRes.status === "fulfilled" ? jRes.value : null);
      setAppointments(apptsRes.status === "fulfilled" ? apptsRes.value : []);
      setRegistrations(regsRes.status === "fulfilled" ? regsRes.value : []);
      setFollowUps(fuRes.status === "fulfilled" ? fuRes.value : []);
      setNotifications(notifRes.status === "fulfilled" ? notifRes.value : []);
      if (docsRes.status === "fulfilled" && Array.isArray(docsRes.value)) {
        setDoctors(Object.fromEntries(docsRes.value.map((d) => [d.id, d])));
      }

      if (visitsRes.status === "fulfilled" && visitsRes.value.length > 0) {
        const activeVisit =
          visitsRes.value.find((v) => v.status !== "discharged" && v.status !== "cancelled") ||
          visitsRes.value[0];
        try {
          setQueuePos(await api.queue.position(activeVisit.id));
        } catch {
          setQueuePos(null);
        }
      } else {
        setQueuePos(null);
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setMissingProfile(true);
      } else {
        setError(err instanceof ApiError ? err.detail : "Failed to load dashboard.");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  const handleStartJourney = async () => {
    setError(null);
    try {
      const created = await api.journeys.create({
        preferred_language: patient?.preferred_language || "en",
      });
      setJourney(created);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not start journey.");
    }
  };

  const handleMarkNotificationRead = async (notifId: string) => {
    try {
      const updated = await api.notifications.markRead(notifId);
      setNotifications((prev) => prev.map((n) => (n.id === notifId ? updated : n)));
    } catch {
      // Non-critical in-app read toggle
    }
  };

  if (loading) {
    return <LoadingState message="Loading your dashboard" />;
  }

  if (missingProfile) {
    return (
      <EmptyState
        icon={UserPlus}
        title="Complete your patient profile"
        description="Before booking appointments or starting a hospital journey, please create your patient profile."
        action={<ButtonLink to="/patient/profile">Create patient profile</ButtonLink>}
      />
    );
  }

  const upcoming = appointments
    .filter((a) => a.status === "confirmed" || a.status === "pending")
    .sort((a, b) => a.scheduled_at.localeCompare(b.scheduled_at));
  const nextAppointment = upcoming[0] ?? null;
  const nextDoctor = nextAppointment ? doctors[nextAppointment.doctor_id] : undefined;
  const latestRegistration = registrations[0] || null;
  const registrationDone = latestRegistration?.verification_status === "verified";
  const upcomingFollowUps = followUps.filter((f) => f.status === "scheduled");
  const unreadCount = notifications.filter((n) => n.delivery_status === "delivered" && !n.is_read).length;
  const recent = notifications.slice(0, 5);
  const displayName = patient ? `${patient.first_name} ${patient.last_name}` : user?.full_name;

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Welcome back, ${displayName}`}
        description={
          <>
            Patient code <span className="font-semibold text-ink-2">{patient?.patient_code}</span>
          </>
        }
        actions={
          <ButtonLink to="/patient/appointments/book">
            <CalendarPlus className="h-4 w-4" aria-hidden="true" /> Book an appointment
          </ButtonLink>
        }
      />

      <ErrorAlert message={error} />

      <div className="grid gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section
          aria-label="Next appointment"
          className="flex flex-col justify-between gap-6 rounded-2xl bg-brand-800 p-6 text-white"
        >
          {nextAppointment ? (
            <>
              <div className="space-y-1">
                <div className="flex items-center gap-2 text-sm font-semibold text-brand-100">
                  Next appointment
                  <span className="rounded-full bg-white/15 px-2 py-0.5 text-xs">{humanize(nextAppointment.status)}</span>
                </div>
                <div className="text-3xl font-semibold tracking-tight">
                  {formatHospitalTime(nextAppointment.scheduled_at)}
                </div>
                <div className="text-lg text-brand-50">{formatHospitalDateLong(nextAppointment.scheduled_at)}</div>
                <div className="pt-2 text-brand-100">
                  {nextDoctor ? `${nextDoctor.full_name}, ${nextDoctor.specialisation}` : "Outpatient consultation"}
                  {nextAppointment.reason_for_visit ? ` · ${nextAppointment.reason_for_visit}` : ""}
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                <Link
                  to="/patient/visits"
                  className="inline-flex h-10 items-center gap-2 rounded-md bg-white px-4 text-sm font-semibold text-brand-800 transition-colors hover:bg-brand-50"
                >
                  Check in <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </Link>
                <Link
                  to="/patient/appointments"
                  className="inline-flex h-10 items-center rounded-md border border-white/40 px-4 text-sm font-semibold text-white transition-colors hover:bg-white/10"
                >
                  Manage appointments
                </Link>
              </div>
            </>
          ) : (
            <>
              <div className="space-y-2">
                <div className="text-sm font-semibold text-brand-100">Next appointment</div>
                <div className="text-2xl font-semibold tracking-tight">Nothing booked yet</div>
                <p className="max-w-md text-brand-100">
                  No upcoming confirmed appointment. Pick a doctor and a time that suits you.
                </p>
              </div>
              <div>
                <Link
                  to="/patient/appointments/book"
                  className="inline-flex h-10 items-center gap-2 rounded-md bg-white px-4 text-sm font-semibold text-brand-800 transition-colors hover:bg-brand-50"
                >
                  Book an appointment <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </Link>
              </div>
            </>
          )}
        </section>

        <SectionCard
          title="Live queue"
          action={queuePos ? <StatusBadge status={queuePos.queue_entry.status} /> : undefined}
        >
          {queuePos ? (
            <div className="space-y-3">
              <div className="text-2xl font-semibold tracking-tight text-ink">
                Ticket {queuePos.queue_entry.ticket_code}
              </div>
              <p className="text-sm text-ink-2">
                Patients ahead of you: <strong className="text-ink">{queuePos.position_ahead}</strong> · Est. wait:{" "}
                <strong className="text-ink">~{queuePos.estimated_wait_minutes} min</strong>{" "}
                <span className="text-caption text-ink-3">(estimate)</span>
              </p>
              <Link to="/patient/visits" className="inline-flex items-center gap-1 text-sm font-semibold text-brand-700 hover:underline">
                Open live queue <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            </div>
          ) : (
            <div className="space-y-3">
              <p className="flex items-start gap-2 text-sm text-ink-3">
                <Ticket className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                No active queue ticket. Check in on arrival from Visit &amp; queue.
              </p>
              <Link to="/patient/visits" className="inline-flex items-center gap-1 text-sm font-semibold text-brand-700 hover:underline">
                Visit &amp; queue <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            </div>
          )}
        </SectionCard>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <SectionCard
          title="Your journey"
          action={
            journey ? (
              <Link to="/patient/journey" className="text-sm font-semibold text-brand-700 hover:underline">
                View details
              </Link>
            ) : undefined
          }
        >
          {journey ? (
            <JourneyProgress journey={journey} />
          ) : (
            <div className="space-y-3">
              <p className="text-sm text-ink-3">No active hospital journey yet.</p>
              <Button size="sm" onClick={() => void handleStartJourney()}>
                Start new journey
              </Button>
            </div>
          )}
        </SectionCard>

        <SectionCard title="Registration">
          {latestRegistration ? (
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-3">
                <StatusBadge status={latestRegistration.verification_status} />
                <span className="text-sm text-ink-3">
                  Submitted {formatHospitalDate(latestRegistration.created_at)}
                </span>
              </div>
              {latestRegistration.rejection_reason && (
                <p className="rounded-lg border border-danger-line bg-danger-soft p-3 text-sm text-danger-ink">
                  Note from the hospital: {latestRegistration.rejection_reason}
                </p>
              )}
              <Link to="/patient/registration" className="inline-flex items-center gap-1 text-sm font-semibold text-brand-700 hover:underline">
                {registrationDone ? "View registration" : "View or update registration"}
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            </div>
          ) : (
            <div className="space-y-3">
              <p className="text-sm text-ink-3">Pre-registration has not been submitted yet. It saves time at the front desk.</p>
              <ButtonLink to="/patient/registration" size="sm" variant="secondary">
                Complete registration
              </ButtonLink>
            </div>
          )}
        </SectionCard>
      </div>

      <CareSummary />

      <section aria-label="Quick actions">
        <h2 className="mb-3 text-heading text-ink">Quick actions</h2>
        <ul className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          {QUICK_ACTIONS.map((a) => (
            <li key={a.to}>
              <Link
                to={a.to}
                className="flex h-full min-h-[5.5rem] flex-col justify-between gap-3 rounded-xl border border-line bg-surface p-4 text-sm font-semibold text-ink transition-colors hover:border-brand-300 hover:bg-brand-50"
              >
                <a.icon className="h-5 w-5 text-brand-700" aria-hidden="true" />
                {a.label}
              </Link>
            </li>
          ))}
        </ul>
      </section>

      <SectionCard
        title="Recent activity"
        description={unreadCount > 0 ? `${unreadCount} unread` : undefined}
        action={
          <Link to="/patient/follow-ups" className="text-sm font-semibold text-brand-700 hover:underline">
            View follow-ups
          </Link>
        }
        flush
      >
        {upcomingFollowUps.length === 0 && recent.length === 0 ? (
          <p className="px-5 pb-5 text-sm text-ink-3">No follow-up reminders or notifications yet.</p>
        ) : (
          <ul className="divide-y divide-line border-t border-line">
            {upcomingFollowUps.map((fu) => (
              <li key={fu.id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3">
                <div className="text-sm">
                  <span className="font-semibold text-ink">Follow-up on {formatDateOnly(fu.scheduled_date)}</span>
                  {fu.notes && <span className="text-ink-3"> · {fu.notes}</span>}
                </div>
                <StatusBadge status={fu.status} />
              </li>
            ))}
            {recent.map((n) => {
              const unread = !n.is_read && n.delivery_status === "delivered";
              return (
                <li
                  key={n.id}
                  className={cn("flex flex-wrap items-center justify-between gap-2 px-5 py-3", unread && "bg-brand-50")}
                >
                  <div className="min-w-0">
                    <div className="text-sm font-medium text-ink">{n.message}</div>
                    <div className="text-caption text-ink-3">
                      {humanize(n.notification_type)} · {formatHospitalDateTimeShort(n.scheduled_at)}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={n.delivery_status} />
                    {unread && (
                      <Button size="sm" variant="outline" onClick={() => void handleMarkNotificationRead(n.id)}>
                        Mark read
                      </Button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </SectionCard>
    </div>
  );
}
