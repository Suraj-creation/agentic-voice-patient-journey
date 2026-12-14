import { CalendarPlus, Clock } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { ApiError, api } from "@/api/client";
import {
  EmptyState,
  ErrorAlert,
  LoadingState,
  SuccessAlert,
} from "@/components/common/FeedbackStates";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type {
  AvailableSlotRead,
  DepartmentRead,
  DoctorRead,
  PatientJourneyRead,
} from "@/types/api";

function defaultTomorrow(): string {
  const d = new Date(Date.now() + 86400 * 1000);
  return d.toISOString().slice(0, 10);
}

export function BookAppointmentPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const [departments, setDepartments] = useState<DepartmentRead[]>([]);
  const [doctors, setDoctors] = useState<DoctorRead[]>([]);
  const [departmentId, setDepartmentId] = useState("");
  const [doctorId, setDoctorId] = useState(searchParams.get("doctorId") || "");
  const [targetDate, setTargetDate] = useState(defaultTomorrow());
  const [reason, setReason] = useState("");
  const [slots, setSlots] = useState<AvailableSlotRead[]>([]);
  const [journey, setJourney] = useState<PatientJourneyRead | null>(null);
  const [loadingSlots, setLoadingSlots] = useState(false);
  const [bookingSlot, setBookingSlot] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      api.departments.list(),
      api.doctors.list(),
      api.journeys.current().catch(() => null),
    ]).then(([depts, docs, curJourney]) => {
      setDepartments(depts);
      setDoctors(docs);
      setJourney(curJourney);
    });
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
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load available slots.");
    } finally {
      setLoadingSlots(false);
    }
  }, [targetDate, doctorId, departmentId]);

  useEffect(() => {
    loadSlots();
  }, [loadSlots]);

  const handleBook = async (slot: AvailableSlotRead) => {
    setError(null);
    setSuccess(null);
    const slotKey = `${slot.doctor_id}-${slot.scheduled_at}`;
    setBookingSlot(slotKey);
    try {
      let activeJourney = journey;
      if (!activeJourney) {
        activeJourney = await api.journeys.create({ preferred_language: "en" });
        setJourney(activeJourney);
      }
      await api.appointments.book({
        doctor_id: slot.doctor_id,
        journey_id: activeJourney.id,
        scheduled_at: slot.scheduled_at,
        duration_minutes: slot.duration_minutes,
        reason_for_visit: reason.trim() || undefined,
      });
      setSuccess(
        `Appointment confirmed with ${slot.doctor_name} at ${new Date(slot.scheduled_at).toLocaleString()}.`
      );
      await loadSlots();
      setTimeout(() => navigate("/patient/appointments"), 1200);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Booking failed.");
    } finally {
      setBookingSlot(null);
    }
  };

  const deptMap = new Map(departments.map((d) => [d.id, d]));

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Book an Appointment</h1>
        <p className="text-xs text-muted-foreground">
          Select a department, doctor, and date to view real-time available slots.
        </p>
      </div>

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center gap-2 text-sm">
            <CalendarPlus className="h-4 w-4 text-primary" /> Search Available Slots
          </CardTitle>
        </CardHeader>
        <CardContent className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="space-y-1">
            <Label htmlFor="book-dept">Department</Label>
            <select
              id="book-dept"
              value={departmentId}
              onChange={(e) => {
                setDepartmentId(e.target.value);
                setDoctorId("");
              }}
              className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
            >
              <option value="">All Departments</option>
              {departments.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1">
            <Label htmlFor="book-doctor">Doctor</Label>
            <select
              id="book-doctor"
              value={doctorId}
              onChange={(e) => setDoctorId(e.target.value)}
              className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
            >
              <option value="">All Doctors</option>
              {doctors
                .filter((d) => !departmentId || d.department_id === departmentId)
                .map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.full_name}
                  </option>
                ))}
            </select>
          </div>

          <div className="space-y-1">
            <Label htmlFor="book-date">Date</Label>
            <Input
              id="book-date"
              type="date"
              value={targetDate}
              onChange={(e) => setTargetDate(e.target.value)}
            />
          </div>

          <div className="space-y-1">
            <Label htmlFor="book-reason">Reason for Visit</Label>
            <Input
              id="book-reason"
              placeholder="e.g., Routine checkup"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </div>
        </CardContent>
      </Card>

      {loadingSlots ? (
        <LoadingState message="Checking available slots..." />
      ) : slots.length === 0 ? (
        <EmptyState
          title="No Open Slots Found"
          description="Try another date, doctor, or department."
        />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {slots.map((slot) => {
            const key = `${slot.doctor_id}-${slot.scheduled_at}`;
            const dept = deptMap.get(slot.department_id);
            return (
              <Card key={key}>
                <CardContent className="flex items-center justify-between gap-3 p-4 text-xs">
                  <div className="space-y-1">
                    <div className="font-semibold text-slate-900">{slot.doctor_name}</div>
                    <div className="text-muted-foreground">{dept?.name || "Department"}</div>
                    <div className="flex items-center gap-1 font-medium text-primary">
                      <Clock className="h-3.5 w-3.5" />
                      {new Date(slot.scheduled_at).toLocaleTimeString([], {
                        hour: "2-digit",
                        minute: "2-digit",
                      })}{" "}
                      ({slot.duration_minutes} min)
                    </div>
                  </div>
                  <Button
                    size="sm"
                    disabled={bookingSlot === key}
                    onClick={() => handleBook(slot)}
                  >
                    {bookingSlot === key ? "Booking..." : "Book"}
                  </Button>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
