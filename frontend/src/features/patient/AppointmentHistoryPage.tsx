import { Calendar, RefreshCw, XCircle } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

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
import { Input } from "@/components/ui/input";
import type { AppointmentRead, AvailableSlotRead, DoctorRead } from "@/types/api";

export function AppointmentHistoryPage() {
  const [appointments, setAppointments] = useState<AppointmentRead[]>([]);
  const [doctors, setDoctors] = useState<Record<string, DoctorRead>>({});
  const [rescheduleId, setRescheduleId] = useState<string | null>(null);
  const [rescheduleDate, setRescheduleDate] = useState(
    new Date(Date.now() + 86400 * 1000).toISOString().slice(0, 10)
  );
  const [openSlots, setOpenSlots] = useState<AvailableSlotRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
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
    loadAll();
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
      setSuccess(`Rescheduled to ${new Date(slot.scheduled_at).toLocaleString()}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reschedule appointment.");
    } finally {
      setBusyId(null);
    }
  };

  if (loading) return <LoadingState message="Loading appointment history..." />;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Appointment History</h1>
          <p className="text-xs text-muted-foreground">
            View upcoming and past appointments, reschedule, or cancel.
          </p>
        </div>
        <Link to="/patient/appointments/book">
          <Button size="sm">Book New Appointment</Button>
        </Link>
      </div>

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      {appointments.length === 0 ? (
        <EmptyState
          title="No Appointments Yet"
          description="Browse available doctors and book your first hospital visit."
          action={
            <Link to="/patient/appointments/book">
              <Button>Book Appointment</Button>
            </Link>
          }
        />
      ) : (
        <div className="space-y-3">
          {appointments.map((appt) => {
            const doc = doctors[appt.doctor_id];
            const canModify = appt.status === "confirmed" || appt.status === "pending";
            const isRescheduling = rescheduleId === appt.id;
            return (
              <Card key={appt.id}>
                <CardHeader className="pb-2">
                  <CardTitle className="flex flex-wrap items-center justify-between gap-2 text-sm">
                    <span className="flex items-center gap-2">
                      <Calendar className="h-4 w-4 text-primary" />
                      {doc ? `${doc.full_name} (${doc.specialisation})` : "Doctor"}
                    </span>
                    <Badge
                      variant={
                        appt.status === "confirmed"
                          ? "success"
                          : appt.status === "cancelled"
                            ? "secondary"
                            : "outline"
                      }
                    >
                      {appt.status}
                    </Badge>
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="font-semibold text-slate-900">
                        {new Date(appt.scheduled_at).toLocaleString()} ({appt.duration_minutes} min)
                      </div>
                      {appt.reason_for_visit && (
                        <div className="text-muted-foreground">Reason: {appt.reason_for_visit}</div>
                      )}
                    </div>
                    {canModify && (
                      <div className="flex gap-2">
                        <Button
                          size="sm"
                          variant={isRescheduling ? "default" : "outline"}
                          onClick={() => setRescheduleId(isRescheduling ? null : appt.id)}
                          className="gap-1"
                        >
                          <RefreshCw className="h-3.5 w-3.5" />
                          {isRescheduling ? "Close" : "Reschedule"}
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={busyId === appt.id}
                          onClick={() => handleCancel(appt.id)}
                          className="gap-1"
                        >
                          <XCircle className="h-3.5 w-3.5" /> Cancel
                        </Button>
                      </div>
                    )}
                  </div>

                  {isRescheduling && (
                    <div className="space-y-2 rounded-md border bg-slate-50 p-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold">Pick new date:</span>
                        <Input
                          type="date"
                          value={rescheduleDate}
                          onChange={(e) => setRescheduleDate(e.target.value)}
                          className="h-8 w-44"
                        />
                      </div>
                      {openSlots.length === 0 ? (
                        <p className="text-muted-foreground">No free slots on that date.</p>
                      ) : (
                        <div className="flex flex-wrap gap-2">
                          {openSlots.map((slot) => (
                            <Button
                              key={slot.scheduled_at}
                              size="sm"
                              variant="outline"
                              disabled={busyId === appt.id}
                              onClick={() => handleReschedule(appt.id, slot)}
                            >
                              {new Date(slot.scheduled_at).toLocaleTimeString([], {
                                hour: "2-digit",
                                minute: "2-digit",
                              })}
                            </Button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
