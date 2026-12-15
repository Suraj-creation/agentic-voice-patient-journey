import { RefreshCw, UserCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { ApiError, api } from "@/api/client";
import {
  EmptyState,
  ErrorAlert,
  LoadingState,
  SuccessAlert,
} from "@/components/common/FeedbackStates";
import { PageHeader } from "@/components/common/PageHeader";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { formatDateOnly, formatHospitalDateTime } from "@/lib/hospitalTime";
import { cn } from "@/lib/utils";
import type {
  AppointmentRead,
  QueueBoardItemRead,
  QueuePositionRead,
  VisitRead,
} from "@/types/api";

export function VisitQueueStatusPage() {
  const [visits, setVisits] = useState<VisitRead[]>([]);
  const [appointments, setAppointments] = useState<AppointmentRead[]>([]);
  const [queuePosition, setQueuePosition] = useState<QueuePositionRead | null>(null);
  const [board, setBoard] = useState<QueueBoardItemRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [checkingIn, setCheckingIn] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setError(null);
    try {
      const [vs, appts] = await Promise.all([api.visits.list(), api.appointments.list()]);
      setVisits(vs);
      setAppointments(appts);

      const activeVisit =
        vs.find((v) => v.status !== "discharged" && v.status !== "cancelled") || vs[0];
      if (activeVisit) {
        try {
          const qp = await api.queue.position(activeVisit.id);
          setQueuePosition(qp);
          const deptBoard = await api.queue.departmentBoard(qp.queue_entry.department_id);
          setBoard(deptBoard);
        } catch {
          setQueuePosition(null);
          setBoard([]);
        }
      } else {
        setQueuePosition(null);
        setBoard([]);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load visit status.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
    const timer = setInterval(loadData, 10000);
    return () => clearInterval(timer);
  }, [loadData]);

  const handleCheckIn = async (appt: AppointmentRead) => {
    setCheckingIn(true);
    setError(null);
    setSuccess(null);
    try {
      await api.visits.checkIn({
        appointment_id: appt.id,
        journey_id: appt.journey_id,
        doctor_id: appt.doctor_id,
      });
      setSuccess("Checked in! Hospital staff will assign your department queue ticket.");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Check-in failed.");
    } finally {
      setCheckingIn(false);
    }
  };

  if (loading) return <LoadingState message="Loading visit and queue status..." />;

  const confirmedAppt = appointments.find((a) => a.status === "confirmed") || null;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Visit & queue"
        description="Check in for your appointment and follow your place in the department queue."
        actions={
          <Button variant="outline" onClick={loadData}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" /> Refresh
          </Button>
        }
      />

      {error && (
        <div className="space-y-2">
          <ErrorAlert message={error} />
          <Button size="sm" variant="outline" onClick={loadData}>
            Retry
          </Button>
        </div>
      )}
      <SuccessAlert message={success} />

      {confirmedAppt && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-brand-200 bg-brand-50 p-4">
          <div className="min-w-0">
            <p className="text-heading text-ink">Your appointment is ready for check-in</p>
            <p className="text-sm text-ink-2">
              Scheduled for {formatHospitalDateTime(confirmedAppt.scheduled_at)}
            </p>
          </div>
          <Button disabled={checkingIn} onClick={() => handleCheckIn(confirmedAppt)}>
            <UserCheck className="h-4 w-4" aria-hidden="true" />
            {checkingIn ? "Checking in..." : "Self Check-In"}
          </Button>
        </div>
      )}

      {queuePosition && (
        <section
          aria-label="Your queue position"
          className="rounded-xl border border-line bg-surface p-5 sm:p-6"
        >
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-sm font-medium text-ink-3">Your ticket</p>
              <p className="text-display tabular-nums text-ink">{queuePosition.queue_entry.ticket_code}</p>
              <p className="text-sm text-ink-3">
                For {formatDateOnly(queuePosition.queue_entry.queue_date)}
              </p>
            </div>
            <StatusBadge status={queuePosition.queue_entry.status} />
          </div>

          <dl className="mt-5 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line">
            <div className="bg-surface px-4 py-3">
              <dt className="text-sm font-medium text-ink-3">Patients ahead</dt>
              <dd className="mt-1 text-stat tabular-nums text-ink">{queuePosition.position_ahead}</dd>
            </div>
            <div className="bg-surface px-4 py-3">
              <dt className="text-sm font-medium text-ink-3">Estimated wait</dt>
              <dd className="mt-1 text-stat tabular-nums text-ink">
                ~{queuePosition.estimated_wait_minutes} min
                <span className="ml-1.5 text-caption font-normal text-ink-3">(estimate)</span>
              </dd>
            </div>
          </dl>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
            <p className="max-w-xl text-caption text-ink-3">{queuePosition.wait_time_disclaimer}</p>
            <p className="flex items-center gap-2 text-caption text-ink-3" role="status">
              <span className="live-dot" aria-hidden="true" />
              Updates every 10 seconds
            </p>
          </div>
        </section>
      )}

      {board.length > 0 && (
        <SectionCard
          title="Department queue"
          description="Other patients are shown by ticket only, to protect their privacy."
        >
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {board.map((item) => (
              <li
                key={item.queue_id}
                className={cn(
                  "rounded-lg border p-3.5",
                  item.is_mine ? "border-brand-700 bg-brand-50" : "border-line bg-surface"
                )}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-heading tabular-nums text-ink">{item.ticket_code}</span>
                  <StatusBadge status={item.status} />
                </div>
                <p className={cn("mt-1.5 text-sm", item.is_mine ? "font-semibold text-brand-800" : "text-ink-2")}>
                  {item.is_mine ? "Your ticket" : `${item.position_ahead} ahead`}
                </p>
                <p className="text-sm text-ink-3">
                  About {item.estimated_wait_minutes} min (estimate)
                </p>
              </li>
            ))}
          </ul>
        </SectionCard>
      )}

      {visits.length === 0 ? (
        <EmptyState
          title="No hospital visits yet"
          description="Check in here once your appointment is confirmed, or at the front desk when you arrive."
        />
      ) : (
        <SectionCard title="Your visits" flush>
          <ul className="divide-y divide-line">
            {visits.map((v) => (
              <li key={v.id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3.5">
                <div>
                  <p className="text-sm font-semibold text-ink">Checked in</p>
                  <p className="text-sm text-ink-3">{formatHospitalDateTime(v.check_in_at)}</p>
                </div>
                <StatusBadge status={v.status} />
              </li>
            ))}
          </ul>
        </SectionCard>
      )}
    </div>
  );
}
