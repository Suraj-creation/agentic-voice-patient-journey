import { CalendarX2, XCircle } from "lucide-react";
import React, { useCallback, useEffect, useMemo, useState } from "react";

import { ApiError, api } from "@/api/client";
import { DataTable } from "@/components/common/DataTable";
import {
  EmptyState,
  ErrorAlert,
  ListSkeleton,
  SuccessAlert,
} from "@/components/common/FeedbackStates";
import { Field } from "@/components/common/Field";
import { PageHeader } from "@/components/common/PageHeader";
import { PersonAvatar } from "@/components/common/PersonAvatar";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { formatHospitalDateTimeShort, formatHospitalTime, hospitalToday } from "@/lib/hospitalTime";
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
  const [search, setSearch] = useState("");
  const [selectedPatientId, setSelectedPatientId] = useState("");
  const [selectedDoctorId, setSelectedDoctorId] = useState("");
  const [targetDate, setTargetDate] = useState(hospitalToday(1));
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

  const patientMap = useMemo(() => new Map(patients.map((p) => [p.id, p])), [patients]);
  const doctorMap = useMemo(() => new Map(doctors.map((d) => [d.id, d])), [doctors]);

  const term = search.trim().toLowerCase();
  const rows = appointments.filter((a) => {
    if (!term) return true;
    const pt = patientMap.get(a.patient_id);
    const doc = doctorMap.get(a.doctor_id);
    return [pt?.first_name, pt?.last_name, pt?.patient_code, doc?.full_name]
      .filter(Boolean)
      .some((v) => v!.toLowerCase().includes(term));
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Appointments"
        description="See every booking, book on behalf of a patient, or release a slot by cancelling."
      />

      <ErrorAlert message={error} />
      {error && !loading && (
        <Button variant="outline" size="sm" onClick={loadData}>
          Retry
        </Button>
      )}
      <SuccessAlert message={success} />

      <div className="grid gap-6 lg:grid-cols-12">
        <SectionCard
          title="Book for patient"
          description="Pick a doctor and date to see open slots."
          className="lg:col-span-4 lg:self-start"
        >
          <form onSubmit={handleBook} className="space-y-3">
            <Field id="sa-patient" label="Patient">
              <Select value={selectedPatientId} onChange={(e) => setSelectedPatientId(e.target.value)}>
                {patients.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.first_name} {p.last_name} ({p.patient_code})
                  </option>
                ))}
              </Select>
            </Field>
            <Field id="sa-doctor" label="Doctor">
              <Select value={selectedDoctorId} onChange={(e) => setSelectedDoctorId(e.target.value)}>
                {doctors.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.full_name} ({d.specialisation})
                  </option>
                ))}
              </Select>
            </Field>
            <Field id="sa-date" label="Date">
              <Input type="date" value={targetDate} onChange={(e) => setTargetDate(e.target.value)} />
            </Field>
            <Field
              id="sa-slot"
              label="Available slot"
              hint={slots.length === 0 ? "Try another date or doctor." : `${slots.length} open`}
            >
              <Select value={selectedSlot} onChange={(e) => setSelectedSlot(e.target.value)}>
                {slots.length === 0 ? (
                  <option value="">No open slots</option>
                ) : (
                  slots.map((s) => (
                    <option key={s.scheduled_at} value={s.scheduled_at}>
                      {formatHospitalTime(s.scheduled_at)}
                    </option>
                  ))
                )}
              </Select>
            </Field>
            <Field id="sa-reason" label="Reason (optional)">
              <Input value={reason} onChange={(e) => setReason(e.target.value)} />
            </Field>
            <Button type="submit" disabled={booking || !selectedSlot} className="w-full">
              {booking ? "Booking..." : "Book Appointment"}
            </Button>
          </form>
        </SectionCard>

        <div className="space-y-3 lg:col-span-8">
          <div className="flex flex-wrap items-end gap-3">
            <div className="min-w-[12rem] flex-1">
              <Input
                aria-label="Search appointments by patient or doctor"
                placeholder="Search patient, code or doctor"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <div className="w-44">
              <Select
                aria-label="Filter appointments by status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
              >
                <option value="">All statuses</option>
                <option value="pending">Pending</option>
                <option value="confirmed">Confirmed</option>
                <option value="checked_in">Checked in</option>
                <option value="completed">Completed</option>
                <option value="cancelled">Cancelled</option>
                <option value="no_show">No show</option>
              </Select>
            </div>
          </div>

          {loading ? (
            <ListSkeleton rows={5} label="Loading appointments" />
          ) : rows.length === 0 ? (
            <EmptyState
              icon={CalendarX2}
              title="No appointments to show"
              description={
                term || statusFilter
                  ? "Nothing matches the current search or status filter. Clear them to see every booking."
                  : "No bookings yet. Use the form to book the first appointment."
              }
              action={
                term || statusFilter ? (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setSearch("");
                      setStatusFilter("");
                    }}
                  >
                    Clear filters
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <>
              <p className="text-sm text-ink-3" aria-live="polite">
                {rows.length} {rows.length === 1 ? "appointment" : "appointments"}
              </p>
              <DataTable caption="Hospital appointments">
                <thead>
                  <tr>
                    <th scope="col">Patient</th>
                    <th scope="col">Doctor</th>
                    <th scope="col">When</th>
                    <th scope="col">Status</th>
                    <th scope="col">
                      <span className="sr-only">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((appt) => {
                    const pt = patientMap.get(appt.patient_id);
                    const doc = doctorMap.get(appt.doctor_id);
                    const ptName = pt ? `${pt.first_name} ${pt.last_name}` : "Unknown patient";
                    return (
                      <tr key={appt.id}>
                        <td>
                          <div className="flex items-center gap-3">
                            <PersonAvatar name={ptName} size="sm" />
                            <span>
                              <span className="block font-medium text-ink">{ptName}</span>
                              {pt && <span className="block text-caption text-ink-3">{pt.patient_code}</span>}
                            </span>
                          </div>
                        </td>
                        <td>{doc?.full_name || "Unassigned"}</td>
                        <td className="whitespace-nowrap">{formatHospitalDateTimeShort(appt.scheduled_at)}</td>
                        <td>
                          <StatusBadge status={appt.status} />
                        </td>
                        <td className="text-right">
                          {(appt.status === "confirmed" || appt.status === "pending") && (
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => handleCancel(appt.id)}
                              aria-label={`Cancel appointment for ${ptName}`}
                              className="gap-1"
                            >
                              <XCircle className="h-3.5 w-3.5" aria-hidden="true" /> Cancel
                            </Button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </DataTable>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
