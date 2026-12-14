import {
  ArrowRight,
  Bell,
  Bot,
  Calendar,
  ClipboardCheck,
  Route,
  Ticket,
  UserPlus,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, api } from "@/api/client";
import { EmptyState, ErrorAlert, LoadingState } from "@/components/common/FeedbackStates";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useAuth } from "@/context/AuthContext";
import type {
  AppointmentRead,
  FollowUpRead,
  NotificationRead,
  PatientJourneyRead,
  PatientRead,
  QueuePositionRead,
  RegistrationRead,
} from "@/types/api";

export function PatientDashboardPage() {
  const { user } = useAuth();
  const [patient, setPatient] = useState<PatientRead | null>(null);
  const [missingProfile, setMissingProfile] = useState(false);
  const [journey, setJourney] = useState<PatientJourneyRead | null>(null);
  const [appointments, setAppointments] = useState<AppointmentRead[]>([]);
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

      const [jRes, apptsRes, regsRes, visitsRes, fuRes, notifRes] = await Promise.allSettled([
        api.journeys.current(),
        api.appointments.list(),
        api.registrations.list(),
        api.visits.list(),
        api.followUps.list(),
        api.notifications.list(),
      ]);

      setJourney(jRes.status === "fulfilled" ? jRes.value : null);
      setAppointments(apptsRes.status === "fulfilled" ? apptsRes.value : []);
      setRegistrations(regsRes.status === "fulfilled" ? regsRes.value : []);
      setFollowUps(fuRes.status === "fulfilled" ? fuRes.value : []);
      setNotifications(notifRes.status === "fulfilled" ? notifRes.value : []);

      if (visitsRes.status === "fulfilled" && visitsRes.value.length > 0) {
        const activeVisit =
          visitsRes.value.find((v) => v.status !== "discharged" && v.status !== "cancelled") ||
          visitsRes.value[0];
        try {
          const qp = await api.queue.position(activeVisit.id);
          setQueuePos(qp);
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
    loadDashboard();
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
    return <LoadingState message="Loading your patient dashboard..." />;
  }

  if (missingProfile) {
    return (
      <EmptyState
        title="Complete Your Patient Profile"
        description="Before booking appointments or starting a hospital journey, please create your synthetic patient profile."
        action={
          <Link to="/patient/profile">
            <Button className="gap-2">
              <UserPlus className="h-4 w-4" /> Create Patient Profile
            </Button>
          </Link>
        }
      />
    );
  }

  const nextAppointment =
    appointments.find((a) => a.status === "confirmed" || a.status === "pending") || null;
  const latestRegistration = registrations[0] || null;
  const upcomingFollowUps = followUps.filter((f) => f.status === "scheduled");
  const visibleNotifications = notifications.slice(0, 6);
  const unreadCount = notifications.filter(
    (n) => n.delivery_status === "delivered" && !n.is_read
  ).length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border bg-white p-5">
        <div>
          <h1 className="text-xl font-bold text-slate-900">
            Welcome back, {patient ? `${patient.first_name} ${patient.last_name}` : user?.full_name}
          </h1>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Patient Code: <span className="font-semibold text-slate-700">{patient?.patient_code}</span>{" "}
            · Language: {(patient?.preferred_language || "en").toUpperCase()}
          </p>
        </div>
        <Link to="/patient/assistant">
          <Button className="gap-2">
            <Bot className="h-4 w-4" /> Open AI Assistant
          </Button>
        </Link>
      </div>

      <ErrorAlert message={error} />

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center justify-between text-sm">
              <span className="flex items-center gap-2">
                <Route className="h-4 w-4 text-primary" /> Current Journey Stage
              </span>
              {journey && <Badge>{journey.current_stage.replace(/_/g, " ")}</Badge>}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {journey ? (
              <>
                <p className="text-muted-foreground">
                  Status: <span className="font-semibold text-slate-900">{journey.status}</span> ·
                  Started {new Date(journey.created_at).toLocaleDateString()}
                </p>
                {journey.status === "interrupted" && (
                  <p className="rounded bg-amber-50 p-2 text-amber-900">
                    Interrupted: {journey.interruption_reason || "Paused"} — resume from Journey Tracker.
                  </p>
                )}
                <Link to="/patient/journey" className="inline-flex items-center gap-1 text-primary hover:underline">
                  View Journey Tracker <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </>
            ) : (
              <div className="space-y-2">
                <p className="text-muted-foreground">No active hospital journey yet.</p>
                <Button size="sm" onClick={handleStartJourney}>
                  Start New Journey
                </Button>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center justify-between text-sm">
              <span className="flex items-center gap-2">
                <Calendar className="h-4 w-4 text-primary" /> Next Appointment
              </span>
              {nextAppointment && <Badge variant="outline">{nextAppointment.status}</Badge>}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {nextAppointment ? (
              <>
                <div className="font-semibold text-slate-900">
                  {new Date(nextAppointment.scheduled_at).toLocaleString()}
                </div>
                <p className="text-muted-foreground">
                  {nextAppointment.reason_for_visit || "Outpatient consultation"}
                </p>
                <Link to="/patient/appointments" className="inline-flex items-center gap-1 text-primary hover:underline">
                  Manage Appointments <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </>
            ) : (
              <div className="space-y-2">
                <p className="text-muted-foreground">No upcoming confirmed appointment.</p>
                <Link to="/patient/appointments/book">
                  <Button size="sm" variant="outline">
                    Book an Appointment
                  </Button>
                </Link>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center justify-between text-sm">
              <span className="flex items-center gap-2">
                <ClipboardCheck className="h-4 w-4 text-primary" /> Registration Status
              </span>
              {latestRegistration && (
                <Badge
                  variant={
                    latestRegistration.verification_status === "verified"
                      ? "success"
                      : latestRegistration.verification_status === "rejected"
                        ? "destructive"
                        : "warning"
                  }
                >
                  {latestRegistration.verification_status}
                </Badge>
              )}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {latestRegistration ? (
              <>
                <p className="text-muted-foreground">
                  Submitted {new Date(latestRegistration.created_at).toLocaleDateString()}
                  {latestRegistration.rejection_reason
                    ? ` · Note: ${latestRegistration.rejection_reason}`
                    : ""}
                </p>
                <Link to="/patient/registration" className="inline-flex items-center gap-1 text-primary hover:underline">
                  View / Update Registration <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </>
            ) : (
              <div className="space-y-2">
                <p className="text-muted-foreground">Pre-registration has not been submitted yet.</p>
                <Link to="/patient/registration">
                  <Button size="sm" variant="outline">
                    Complete Registration
                  </Button>
                </Link>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center justify-between text-sm">
              <span className="flex items-center gap-2">
                <Ticket className="h-4 w-4 text-primary" /> Live Queue Status
              </span>
              {queuePos && <Badge>{queuePos.queue_entry.status}</Badge>}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {queuePos ? (
              <>
                <div className="text-base font-bold text-slate-900">
                  Ticket {queuePos.queue_entry.ticket_code}
                </div>
                <p className="text-muted-foreground">
                  Patients ahead of you: <strong>{queuePos.position_ahead}</strong> ·{" "}
                  Est. Wait: <strong>~{queuePos.estimated_wait_minutes} min</strong>{" "}
                  <span className="text-[11px]">(simulated demo estimate)</span>
                </p>
                <Link to="/patient/visits" className="inline-flex items-center gap-1 text-primary hover:underline">
                  Open Live Queue Tracker <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </>
            ) : (
              <p className="text-muted-foreground">
                No active queue ticket. Check in on arrival from Visit & Queue Status.
              </p>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="flex items-center justify-between text-sm">
            <span className="flex items-center gap-2">
              <Bell className="h-4 w-4 text-primary" /> Follow-Up Reminders & In-App Notifications
              {unreadCount > 0 && <Badge variant="warning">{unreadCount} unread</Badge>}
            </span>
            <Link to="/patient/follow-ups" className="text-xs font-medium text-primary hover:underline">
              View All
            </Link>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs">
          {upcomingFollowUps.length === 0 && visibleNotifications.length === 0 ? (
            <p className="text-muted-foreground">No upcoming follow-up reminders or notifications.</p>
          ) : (
            <div className="space-y-2">
              {upcomingFollowUps.map((fu) => (
                <div key={fu.id} className="flex items-center justify-between rounded-md border p-2.5">
                  <div>
                    <span className="font-semibold text-slate-900">
                      Follow-up on {fu.scheduled_date}
                    </span>
                    {fu.notes && <span className="ml-2 text-muted-foreground">— {fu.notes}</span>}
                  </div>
                  <Badge variant="outline">{fu.status}</Badge>
                </div>
              ))}
              {visibleNotifications.map((n) => (
                <div
                  key={n.id}
                  className={`flex flex-wrap items-center justify-between gap-2 rounded-md border p-2.5 ${
                    !n.is_read && n.delivery_status === "delivered"
                      ? "border-primary/40 bg-primary/5"
                      : "bg-slate-50"
                  }`}
                >
                  <div>
                    <div className="font-medium text-slate-900">{n.message}</div>
                    <div className="text-[11px] text-muted-foreground">
                      {n.notification_type.replace(/_/g, " ")} ·{" "}
                      {new Date(n.scheduled_at).toLocaleString()}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant={n.delivery_status === "delivered" ? "success" : "warning"}>
                      {n.delivery_status}
                    </Badge>
                    {!n.is_read && n.delivery_status === "delivered" && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => handleMarkNotificationRead(n.id)}
                      >
                        Mark Read
                      </Button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
