import { Calendar, PlusCircle, XCircle } from "lucide-react";
import React, { useCallback, useEffect, useState } from "react";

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
import { Label } from "@/components/ui/label";
import type {
  AppointmentRead,
  AppointmentStatus,
  AvailableSlotRead,
  DoctorRead,
  PatientRead,
} from "@/types/api";

export function StaffAppointmentsPage() {
  const [appointments, setAppointments] = useState<AppointmentRead[]>([]);
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [doctors, setDoctors] = useState<DoctorRead[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [selectedPatientId, setSelectedPatientId] = useState("");
  const [selectedDoctorId, setSelectedDoctorId] = useState("");
  const [targetDate, setTargetDate] = useState(
    new Date(Date.now() + 86400 * 1000).toISOString().slice(0, 10)
  );
  const [slots, setSlots] = useState<AvailableSlotRead[]>([]);
  const [selectedSlot, setSelectedSlot] = useState("");
  const [reason, setReason] = useState("");
  const [loading, setLoading] = useState(true);
  const [booking, setBooking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [appts, pts, docs] = await Promise.all([
        api.appointments.list(
          statusFilter ? { status: statusFilter as AppointmentStatus } : undefined
        ),
        api.patients.search(),
        api.doctors.list(),
      ]);
      setAppointments(appts);
      setPatients(pts);
      setDoctors(docs);
      if (!selectedPatientId && pts.length > 0) setSelectedPatientId(pts[0].id);
      if (!selectedDoctorId && docs.length > 0) setSelectedDoctorId(docs[0].id);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load appointments.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, selectedPatientId, selectedDoctorId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  useEffect(() => {
    if (!targetDate || !selectedDoctorId) {
      setSlots([]);
      return;
    }
    api.appointments
      .slots({ targetDate, doctorId: selectedDoctorId })
      .then((res) => {
        setSlots(res);
        setSelectedSlot(res[0]?.scheduled_at || "");
      })
      .catch(() => setSlots([]));
  }, [targetDate, selectedDoctorId]);

  const handleBook = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedPatientId || !selectedDoctorId || !selectedSlot) return;
    setBooking(true);
    setError(null);
    setSuccess(null);
    try {
      await api.appointments.book({
        patient_id: selectedPatientId,
        doctor_id: selectedDoctorId,
        scheduled_at: selectedSlot,
        reason_for_visit: reason.trim() || undefined,
      });
      setReason("");
      setSuccess("Appointment booked for patient.");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Booking failed.");
    } finally {
      setBooking(false);
    }
  };

  const handleCancel = async (id: string) => {
    setError(null);
    setSuccess(null);
    try {
      await api.appointments.cancel(id);
      setSuccess("Appointment cancelled.");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not cancel.");
    }
  };

  const patientMap = new Map(patients.map((p) => [p.id, p]));
  const doctorMap = new Map(doctors.map((d) => [d.id, d]));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Appointment Management</h1>
          <p className="text-xs text-muted-foreground">
            Monitor all hospital bookings, schedule for walk-in patients, or cancel slots.
          </p>
        </div>
        <select
          aria-label="Filter appointments by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="h-9 rounded-md border border-input bg-background px-3 text-xs"
        >
          <option value="">All Statuses</option>
          <option value="confirmed">confirmed</option>
          <option value="checked_in">checked_in</option>
          <option value="completed">completed</option>
          <option value="cancelled">cancelled</option>
        </select>
      </div>

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-4 lg:self-start">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <PlusCircle className="h-4 w-4 text-primary" /> Book for Patient
            </CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleBook} className="space-y-3">
              <div className="space-y-1">
                <Label htmlFor="sa-patient">Patient</Label>
                <select
                  id="sa-patient"
                  value={selectedPatientId}
                  onChange={(e) => setSelectedPatientId(e.target.value)}
                  className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                >
                  {patients.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.first_name} {p.last_name} ({p.patient_code})
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="sa-doctor">Doctor</Label>
                <select
                  id="sa-doctor"
                  value={selectedDoctorId}
                  onChange={(e) => setSelectedDoctorId(e.target.value)}
                  className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                >
                  {doctors.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.full_name} ({d.specialisation})
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="sa-date">Date</Label>
                <Input
                  id="sa-date"
                  type="date"
                  value={targetDate}
                  onChange={(e) => setTargetDate(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="sa-slot">Available Slot</Label>
                <select
                  id="sa-slot"
                  value={selectedSlot}
                  onChange={(e) => setSelectedSlot(e.target.value)}
                  className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                >
                  {slots.length === 0 ? (
                    <option value="">No open slots</option>
                  ) : (
                    slots.map((s) => (
                      <option key={s.scheduled_at} value={s.scheduled_at}>
                        {new Date(s.scheduled_at).toLocaleTimeString([], {
                          hour: "2-digit",
                          minute: "2-digit",
                        })}
                      </option>
                    ))
                  )}
                </select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="sa-reason">Reason (Optional)</Label>
                <Input
                  id="sa-reason"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              </div>
              <Button type="submit" disabled={booking || !selectedSlot} className="w-full">
                {booking ? "Booking..." : "Book Appointment"}
              </Button>
            </form>
          </CardContent>
        </Card>

        <div className="space-y-3 lg:col-span-8">
          {loading ? (
            <LoadingState message="Loading appointments..." />
          ) : appointments.length === 0 ? (
            <EmptyState
              title="No Appointments"
              description="No appointments match the current status filter."
            />
          ) : (
            appointments.map((appt) => {
              const pt = patientMap.get(appt.patient_id);
              const doc = doctorMap.get(appt.doctor_id);
              return (
                <Card key={appt.id}>
                  <CardContent className="flex flex-wrap items-center justify-between gap-2 p-4 text-xs">
                    <div className="space-y-0.5">
                      <div className="flex items-center gap-2 font-semibold text-slate-900">
                        <Calendar className="h-3.5 w-3.5 text-primary" />
                        {pt ? `${pt.first_name} ${pt.last_name} (${pt.patient_code})` : appt.patient_id}
                      </div>
                      <div className="text-muted-foreground">
                        {doc?.full_name || appt.doctor_id} ·{" "}
                        {new Date(appt.scheduled_at).toLocaleString()}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge variant={appt.status === "confirmed" ? "success" : "outline"}>
                        {appt.status}
                      </Badge>
                      {(appt.status === "confirmed" || appt.status === "pending") && (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => handleCancel(appt.id)}
                          className="gap-1"
                        >
                          <XCircle className="h-3.5 w-3.5" /> Cancel
                        </Button>
                      )}
                    </div>
                  </CardContent>
                </Card>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
