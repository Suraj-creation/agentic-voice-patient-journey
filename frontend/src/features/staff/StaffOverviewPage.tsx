import { ArrowRight, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, Navigate } from "react-router-dom";

import { ApiError, api } from "@/api/client";
import { PageHeader } from "@/components/common/PageHeader";
import { SectionCard } from "@/components/common/SectionCard";
import { StatGrid, StatTile } from "@/components/common/StatTile";
import { ErrorAlert, LoadingState } from "@/components/common/FeedbackStates";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/context/AuthContext";
import { formatHospitalTime, hospitalGreeting } from "@/lib/hospitalTime";
import { cn } from "@/lib/utils";
import type { UserRole } from "@/types/api";

interface Counts {
  patients: number;
  upcomingAppointments: number;
  pendingRegistrations: number;
  activeVisits: number;
  draftDischarges: number;
  scheduledFollowUps: number;
  pendingNotifications: number;
}

const EMPTY: Counts = {
  patients: 0,
  upcomingAppointments: 0,
  pendingRegistrations: 0,
  activeVisits: 0,
  draftDischarges: 0,
  scheduledFollowUps: 0,
  pendingNotifications: 0,
};

function OperationsOverview() {
  const { user } = useAuth();
  const [counts, setCounts] = useState<Counts>(EMPTY);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);

  const load = useCallback(() => {
    setLoading(true);
    setError(null);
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
          upcomingAppointments: appts.filter(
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
        setUpdatedAt(new Date().toISOString());
      })
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Failed to load overview."))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (loading && !updatedAt) return <LoadingState message="Loading hospital operations overview..." />;

  const firstName = user?.full_name?.split(/\s+/)[0];

  const work = [
    {
      label: "Registrations awaiting verification",
      hint: "Patient intake forms to approve or reject",
      value: counts.pendingRegistrations,
      to: "/staff/registrations",
    },
    {
      label: "Discharge drafts awaiting approval",
      hint: "Instructions drafted by clinical staff",
      value: counts.draftDischarges,
      to: "/staff/discharge",
    },
    {
      label: "Patient notifications pending delivery",
      hint: "Reminders not yet sent",
      value: counts.pendingNotifications,
      to: "/staff/follow-ups",
    },
    {
      label: "Follow-ups scheduled",
      hint: "Post-visit reviews on the calendar",
      value: counts.scheduledFollowUps,
      to: "/staff/follow-ups",
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title={`${hospitalGreeting()}${firstName ? `, ${firstName}` : ""}`}
        description="Live summary across registration, outpatient queues, discharges and follow-ups."
        actions={
          <>
            {updatedAt && (
              <span className="inline-flex items-center gap-2 text-caption text-ink-3">
                <span className="live-dot" aria-hidden="true" />
                Updated {formatHospitalTime(updatedAt)}
              </span>
            )}
            <Button variant="outline" size="sm" onClick={load} disabled={loading} className="gap-1.5">
              <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} aria-hidden="true" />
              Refresh
            </Button>
          </>
        }
      />

      {error && (
        <div className="space-y-2">
          <ErrorAlert message={error} />
          <Button variant="outline" size="sm" onClick={load}>
            Retry
          </Button>
        </div>
      )}

      <StatGrid>
        <StatTile label="Patients on record" value={counts.patients} to="/staff/patients" />
        <StatTile
          label="Upcoming appointments"
          value={counts.upcomingAppointments}
          hint="Pending or confirmed"
          to="/staff/appointments"
        />
        <StatTile
          label="Active visits"
          value={counts.activeVisits}
          hint="Checked in or in consultation"
          tone={counts.activeVisits > 0 ? "info" : "default"}
          to="/staff/queue"
        />
        <StatTile
          label="Registrations to verify"
          value={counts.pendingRegistrations}
          tone={counts.pendingRegistrations > 0 ? "warning" : "default"}
          to="/staff/registrations"
        />
      </StatGrid>

      <SectionCard title="Work list" description="Items waiting on staff, with a link straight to each queue." flush>
        <ul className="divide-y divide-line">
          {work.map((item) => (
            <li key={item.label}>
              <Link
                to={item.to}
                className="flex items-center justify-between gap-4 px-5 py-3.5 transition-colors hover:bg-brand-50 focus-visible:outline-offset-[-2px]"
              >
                <span className="min-w-0">
                  <span className="block text-sm font-medium text-ink">{item.label}</span>
                  <span className="block text-caption text-ink-3">{item.hint}</span>
                </span>
                <span className="flex items-center gap-3">
                  <span
                    className={cn(
                      "text-heading tabular-nums",
                      item.value > 0 && item !== work[3] ? "text-warning-ink" : "text-ink"
                    )}
                  >
                    {item.value}
                  </span>
                  <ArrowRight className="h-4 w-4 text-ink-3" aria-hidden="true" />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </SectionCard>
    </div>
  );
}

/** Roles with no operations data; they work from the care inbox and their service page. */
const SERVICE_ROLES: UserRole[] = ["pharmacist", "lab_technician", "billing"];

export function StaffOverviewPage() {
  const { user } = useAuth();
  if (user && SERVICE_ROLES.includes(user.role)) return <Navigate to="/staff/inbox" replace />;
  return <OperationsOverview />;
}
