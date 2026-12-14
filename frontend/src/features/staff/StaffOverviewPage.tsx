import {
  Bell,
  Calendar,
  ClipboardCheck,
  FileText,
  Ticket,
  Users,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, api } from "@/api/client";
import { ErrorAlert, LoadingState } from "@/components/common/FeedbackStates";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function StaffOverviewPage() {
  const [counts, setCounts] = useState({
    patients: 0,
    confirmedAppointments: 0,
    pendingRegistrations: 0,
    activeVisits: 0,
    draftDischarges: 0,
    scheduledFollowUps: 0,
    pendingNotifications: 0,
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      api.patients.search(),
      api.appointments.list(),
      api.registrations.list(),
      api.visits.list(),
      api.discharge.list(),
      api.followUps.list(),
      api.notifications.list(),
    ])
      .then(([pts, appts, regs, visits, discharges, followUps, notifs]) => {
        setCounts({
          patients: pts.length,
          confirmedAppointments: appts.filter(
            (a) => a.status === "confirmed" || a.status === "pending"
          ).length,
          pendingRegistrations: regs.filter((r) => r.verification_status === "pending").length,
          activeVisits: visits.filter(
            (v) => v.status !== "discharged" && v.status !== "cancelled"
          ).length,
          draftDischarges: discharges.filter((d) => d.approval_status === "draft").length,
          scheduledFollowUps: followUps.filter((f) => f.status === "scheduled").length,
          pendingNotifications: notifs.filter((n) => n.delivery_status === "pending").length,
        });
      })
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Failed to load overview."))
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <LoadingState message="Loading hospital operations overview..." />;

  const cards = [
    {
      label: "Synthetic Patients",
      value: counts.patients,
      to: "/staff/patients",
      icon: Users,
    },
    {
      label: "Upcoming Appointments",
      value: counts.confirmedAppointments,
      to: "/staff/appointments",
      icon: Calendar,
    },
    {
      label: "Pending Registrations",
      value: counts.pendingRegistrations,
      to: "/staff/registrations",
      icon: ClipboardCheck,
    },
    {
      label: "Active Hospital Visits",
      value: counts.activeVisits,
      to: "/staff/queue",
      icon: Ticket,
    },
    {
      label: "Pending Discharge Approvals",
      value: counts.draftDischarges,
      to: "/staff/discharge",
      icon: FileText,
    },
    {
      label: "Scheduled Follow-Ups",
      value: counts.scheduledFollowUps,
      to: "/staff/follow-ups",
      icon: Bell,
    },
    {
      label: "Pending Notifications",
      value: counts.pendingNotifications,
      to: "/staff/follow-ups",
      icon: Bell,
    },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Hospital Operations Overview</h1>
        <p className="text-xs text-muted-foreground">
          Real-time summary across registration, outpatient queues, discharges, and follow-ups.
        </p>
      </div>

      <ErrorAlert message={error} />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {cards.map((item) => {
          const Icon = item.icon;
          return (
            <Link key={item.label} to={item.to}>
              <Card className="transition-colors hover:border-primary/50">
                <CardHeader className="flex flex-row items-center justify-between pb-2">
                  <CardTitle className="text-xs font-medium text-muted-foreground">
                    {item.label}
                  </CardTitle>
                  <Icon className="h-4 w-4 text-primary" />
                </CardHeader>
                <CardContent>
                  <div className="text-2xl font-bold text-slate-900">{item.value}</div>
                </CardContent>
              </Card>
            </Link>
          );
        })}
      </div>
    </div>
  );
}
