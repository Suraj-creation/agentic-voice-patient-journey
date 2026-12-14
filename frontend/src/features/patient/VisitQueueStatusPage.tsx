import { RefreshCw, Ticket, UserCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { ApiError, api } from "@/api/client";
import {
  EmptyState,
  ErrorAlert,
  LoadingState,
  SuccessAlert,
} from "@/components/common/FeedbackStates";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Visit & Queue Status</h1>
          <p className="text-xs text-muted-foreground">
            Check in for confirmed appointments and monitor your live department queue ticket.
          </p>
        </div>
        <Button size="sm" variant="outline" onClick={loadData} className="gap-1.5">
          <RefreshCw className="h-3.5 w-3.5" /> Refresh
        </Button>
      </div>

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      {confirmedAppt && (
        <Card className="border-primary/30 bg-primary/5">
          <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4 text-xs">
            <div>
              <div className="font-semibold text-slate-900">
                Confirmed Appointment Ready for Check-In
              </div>
              <div className="text-muted-foreground">
                Scheduled: {new Date(confirmedAppt.scheduled_at).toLocaleString()}
              </div>
            </div>
            <Button
              size="sm"
              disabled={checkingIn}
              onClick={() => handleCheckIn(confirmedAppt)}
              className="gap-1.5"
            >
              <UserCheck className="h-4 w-4" />
              {checkingIn ? "Checking In..." : "Self Check-In"}
            </Button>
          </CardContent>
        </Card>
      )}

      {queuePosition && (
        <Card className="border-emerald-200 bg-emerald-50/60">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center justify-between text-sm">
              <span className="flex items-center gap-2">
                <Ticket className="h-4 w-4 text-primary" /> Active Queue Ticket
              </span>
              <Badge>{queuePosition.queue_entry.status}</Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div>
              <div className="text-xl font-bold text-slate-900">
                {queuePosition.queue_entry.ticket_code}
              </div>
              <div className="text-muted-foreground">
                Queue Date: {queuePosition.queue_entry.queue_date}
              </div>
            </div>
            <div className="text-right">
              <div className="text-sm font-semibold text-slate-900">
                Patients ahead: {queuePosition.position_ahead} · Est. Wait: ~
                {queuePosition.estimated_wait_minutes} min
              </div>
              <div className="text-[11px] text-amber-800">
                {queuePosition.wait_time_disclaimer}
              </div>
              <div className="text-muted-foreground">Auto-refreshes every 10s</div>
            </div>
          </CardContent>
        </Card>
      )}

      {board.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Department Queue Board (Anonymized)</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-2 sm:grid-cols-3">
            {board.map((item) => (
              <div
                key={item.queue_id}
                className={`rounded-md border p-3 text-xs ${
                  item.is_mine ? "border-primary bg-accent" : "bg-white"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-bold">{item.ticket_code}</span>
                  <Badge variant="outline">{item.status}</Badge>
                </div>
                <div className="mt-1 text-muted-foreground">
                  {item.is_mine ? "Your Ticket" : `Ahead: ${item.position_ahead}`} · Est. ~
                  {item.estimated_wait_minutes} min (simulated)
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {visits.length === 0 ? (
        <EmptyState
          title="No Hospital Visits Recorded"
          description="Check in on arrival or wait for front-desk check-in."
        />
      ) : (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Your Visits</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {visits.map((v) => (
              <div key={v.id} className="flex items-center justify-between rounded border p-3">
                <div>
                  <div className="font-semibold text-slate-900">
                    Checked in: {new Date(v.check_in_at).toLocaleString()}
                  </div>
                  <div className="text-muted-foreground">Visit ID: {v.id}</div>
                </div>
                <Badge>{v.status}</Badge>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
