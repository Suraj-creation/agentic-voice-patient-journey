import { ArrowLeft, ShieldAlert } from "lucide-react";
import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import { ApiError, api } from "@/api/client";
import { DataTable } from "@/components/common/DataTable";
import {
  EmptyState,
  ErrorAlert,
  LoadingState,
  SuccessAlert,
} from "@/components/common/FeedbackStates";
import { Field } from "@/components/common/Field";
import { PageHeader } from "@/components/common/PageHeader";
import { PersonAvatar } from "@/components/common/PersonAvatar";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button, ButtonLink } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { useAuth } from "@/context/AuthContext";
import { humanize } from "@/lib/format";
import {
  formatDateOnly,
  formatHospitalDateTime,
  formatHospitalDateTimeShort,
} from "@/lib/hospitalTime";
import type {
  AppointmentRead,
  FollowUpRead,
  JourneyHistoryEntry,
  JourneyStage,
  PatientRead,
  RegistrationRead,
  VisitRead,
} from "@/types/api";

const ALL_STAGES: JourneyStage[] = [
  "ENQUIRY",
  "APPOINTMENT",
  "REGISTRATION",
  "VISIT",
  "DISCHARGE",
  "FOLLOW_UP",
  "COMPLETED",
];

export function StaffPatientDetailsPage() {
  const { patientId } = useParams<{ patientId: string }>();
  const { user } = useAuth();
  const [patient, setPatient] = useState<PatientRead | null>(null);
  const [phone, setPhone] = useState("");
  const [language, setLanguage] = useState("en");
  const [address, setAddress] = useState("");
  const [journeys, setJourneys] = useState<JourneyHistoryEntry[]>([]);
  const [overrideStage, setOverrideStage] = useState<JourneyStage>("REGISTRATION");
  const [overrideReason, setOverrideReason] = useState("");
  const [appointments, setAppointments] = useState<AppointmentRead[]>([]);
  const [registrations, setRegistrations] = useState<RegistrationRead[]>([]);
  const [visits, setVisits] = useState<VisitRead[]>([]);
  const [followUps, setFollowUps] = useState<FollowUpRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const canOverride =
    user?.role === "admin" || user?.role === "doctor" || user?.role === "receptionist";

  const loadDetails = useCallback(async () => {
    if (!patientId) return;
    setLoading(true);
    setError(null);
    try {
      const [pt, jHist, appts, regs, vs, fus] = await Promise.all([
        api.patients.getById(patientId),
        api.journeys.history(patientId),
        api.appointments.list({ patientId }),
        api.registrations.list(patientId),
        api.visits.list(patientId),
        api.followUps.list(patientId),
      ]);
      setPatient(pt);
      setPhone(pt.phone || "");
      setLanguage(pt.preferred_language);
      setAddress(pt.address || "");
      setJourneys(jHist);
      setAppointments(appts);
      setRegistrations(regs);
      setVisits(vs);
      setFollowUps(fus);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load patient details.");
    } finally {
      setLoading(false);
    }
  }, [patientId]);

  useEffect(() => {
    loadDetails();
  }, [loadDetails]);

  const handleUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!patientId) return;
    setSaving(true);
    setError(null);
    setSuccess(null);
    try {
      const updated = await api.patients.updateById(patientId, {
        phone: phone.trim() || null,
        preferred_language: language,
        address: address.trim() || null,
      });
      setPatient(updated);
      setSuccess("Patient record updated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update patient.");
    } finally {
      setSaving(false);
    }
  };

  const handleOverride = async (journeyId: string) => {
    setError(null);
    setSuccess(null);
    try {
      await api.journeys.override(journeyId, {
        target_stage: overrideStage,
        reason: overrideReason.trim(),
      });
      setOverrideReason("");
      setSuccess(`Journey moved to ${humanize(overrideStage)}. The change is recorded in the audit trail.`);
      await loadDetails();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Override failed.");
    }
  };

  if (loading) return <LoadingState message="Loading patient details..." />;
  if (!patient)
    return (
      <div className="space-y-4">
        <ErrorAlert message={error || "Patient not found."} />
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={loadDetails}>
            Retry
          </Button>
          <ButtonLink to="/staff/patients" variant="ghost" size="sm">
            Back to directory
          </ButtonLink>
        </div>
      </div>
    );

  const latestJourney = journeys[0] || null;
  const fullName = `${patient.first_name} ${patient.last_name}`;
  const languageName: Record<string, string> = { en: "English", es: "Spanish", hi: "Hindi" };

  return (
    <div className="space-y-6">
      <PageHeader
        title={fullName}
        description={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="tabular-nums">{patient.patient_code}</span>
            <span>Born {patient.date_of_birth ? formatDateOnly(patient.date_of_birth) : "not recorded"}</span>
            <span>{patient.email || "No email"}</span>
          </span>
        }
        actions={
          <>
            <Badge variant="outline">
              {languageName[patient.preferred_language] ?? patient.preferred_language.toUpperCase()}
            </Badge>
            <ButtonLink to="/staff/patients" variant="outline" size="sm" className="gap-1.5">
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" /> Directory
            </ButtonLink>
          </>
        }
      />

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      <div className="grid gap-6 lg:grid-cols-12">
        <SectionCard
          title="Contact and language"
          description="Keep these current so reminders reach the patient."
          className="lg:col-span-5 lg:self-start"
        >
          <div className="mb-4 flex items-center gap-3">
            <PersonAvatar name={fullName} size="lg" />
            <div className="min-w-0">
              <div className="truncate text-heading text-ink">{fullName}</div>
              <div className="text-caption text-ink-3">{patient.patient_code}</div>
            </div>
          </div>
          <form onSubmit={handleUpdate} className="space-y-3">
            <Field id="pd-phone" label="Phone">
              <Input value={phone} onChange={(e) => setPhone(e.target.value)} />
            </Field>
            <Field id="pd-lang" label="Preferred language">
              <Select value={language} onChange={(e) => setLanguage(e.target.value)}>
                <option value="en">English</option>
                <option value="es">Español</option>
                <option value="hi">हिन्दी</option>
              </Select>
            </Field>
            <Field id="pd-addr" label="Address">
              <Input value={address} onChange={(e) => setAddress(e.target.value)} />
            </Field>
            <Button type="submit" size="sm" disabled={saving}>
              {saving ? "Saving..." : "Update Patient Info"}
            </Button>
          </form>
        </SectionCard>

        <div className="space-y-6 lg:col-span-7">
          <SectionCard
            title="Care journey"
            description={`${journeys.length} ${journeys.length === 1 ? "journey" : "journeys"} on record, newest first.`}
          >
            {!latestJourney ? (
              <p className="text-sm text-ink-3">
                No journey yet. One starts when the patient books an appointment or enquires.
              </p>
            ) : (
              <div className="space-y-4">
                {canOverride && (
                  <div className="space-y-3 rounded-lg border border-warning-line bg-warning-soft p-4">
                    <div className="flex items-center gap-2 text-sm font-semibold text-warning-ink">
                      <ShieldAlert className="h-4 w-4" aria-hidden="true" />
                      Authorised staff stage override
                    </div>
                    <div className="grid gap-3 sm:grid-cols-[11rem_1fr]">
                      <Field id="pd-override-stage" label="Move to stage">
                        <Select
                          value={overrideStage}
                          onChange={(e) => setOverrideStage(e.target.value as JourneyStage)}
                        >
                          {ALL_STAGES.map((st) => (
                            <option key={st} value={st}>
                              {humanize(st)}
                            </option>
                          ))}
                        </Select>
                      </Field>
                      <Field
                        id="pd-override-reason"
                        label="Reason for audit trail"
                        hint="At least 5 characters. Recorded against your account."
                      >
                        <Input
                          value={overrideReason}
                          onChange={(e) => setOverrideReason(e.target.value)}
                        />
                      </Field>
                    </div>
                    <Button
                      size="sm"
                      disabled={overrideReason.trim().length < 5}
                      onClick={() => handleOverride(latestJourney.journey.id)}
                    >
                      Apply Override
                    </Button>
                  </div>
                )}

                {journeys.map((j) => (
                  <div key={j.journey.id} className="rounded-lg border border-line p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-sm font-semibold text-ink">
                        Started {formatHospitalDateTime(j.journey.created_at)}
                      </span>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <StatusBadge status={j.journey.status} />
                        <Badge variant="outline">{humanize(j.journey.current_stage)}</Badge>
                      </div>
                    </div>
                    <ol className="mt-3 space-y-2 border-t border-line pt-3">
                      {j.events.map((ev) => (
                        <li key={ev.id} className="flex flex-wrap justify-between gap-x-4 gap-y-0.5 text-sm">
                          <span className="min-w-0 text-ink-2">
                            <span className="font-medium text-ink">
                              {ev.from_stage ? `${humanize(ev.from_stage)} to ` : "Started at "}
                              {humanize(ev.to_stage)}
                            </span>
                            <span className="text-ink-3">
                              {" "}
                              · {humanize(ev.event_type)} · {humanize(ev.trigger_source)}
                            </span>
                            {ev.notes && <span className="block text-ink-3">{ev.notes}</span>}
                          </span>
                          <span className="shrink-0 text-caption tabular-nums text-ink-3">
                            {formatHospitalDateTimeShort(ev.created_at)}
                          </span>
                        </li>
                      ))}
                    </ol>
                  </div>
                ))}
              </div>
            )}
          </SectionCard>
        </div>
      </div>

      <SectionCard
        title="Appointments, visits and follow-ups"
        description={`${appointments.length} appointments, ${registrations.length} registrations, ${visits.length} visits, ${followUps.length} follow-ups.`}
        flush
      >
        {appointments.length + visits.length + followUps.length === 0 ? (
          <div className="px-5 pb-5">
            <EmptyState
              title="Nothing booked yet"
              description="Appointments, visits and follow-ups for this patient will be listed here."
              action={
                <ButtonLink to="/staff/appointments" variant="outline" size="sm">
                  Book an appointment
                </ButtonLink>
              }
            />
          </div>
        ) : (
          <div className="px-5 pb-5">
            <DataTable caption="Appointments, visits and follow-ups for this patient">
              <thead>
                <tr>
                  <th scope="col">Type</th>
                  <th scope="col">When</th>
                  <th scope="col">Status</th>
                </tr>
              </thead>
              <tbody>
                {appointments.map((a) => (
                  <tr key={a.id}>
                    <td>Appointment</td>
                    <td>{formatHospitalDateTime(a.scheduled_at)}</td>
                    <td>
                      <StatusBadge status={a.status} />
                    </td>
                  </tr>
                ))}
                {visits.map((v) => (
                  <tr key={v.id}>
                    <td>Visit</td>
                    <td>{formatHospitalDateTime(v.check_in_at)}</td>
                    <td>
                      <StatusBadge status={v.status} />
                    </td>
                  </tr>
                ))}
                {followUps.map((f) => (
                  <tr key={f.id}>
                    <td>Follow-up</td>
                    <td>{formatDateOnly(f.scheduled_date)}</td>
                    <td>
                      <StatusBadge status={f.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          </div>
        )}
      </SectionCard>
    </div>
  );
}
