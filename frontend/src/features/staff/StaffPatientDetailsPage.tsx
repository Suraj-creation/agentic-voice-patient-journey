import { ArrowLeft, ShieldAlert, User } from "lucide-react";
import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ApiError, api } from "@/api/client";
import {
  ErrorAlert,
  LoadingState,
  SuccessAlert,
} from "@/components/common/FeedbackStates";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/context/AuthContext";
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
      setSuccess(`Journey stage overridden to ${overrideStage} with audit record.`);
      await loadDetails();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Override failed.");
    }
  };

  if (loading) return <LoadingState message="Loading patient details..." />;
  if (!patient) return <ErrorAlert message={error || "Patient not found."} />;

  const latestJourney = journeys[0] || null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-3">
          <Link to="/staff/patients">
            <Button size="sm" variant="outline" className="gap-1">
              <ArrowLeft className="h-3.5 w-3.5" /> Directory
            </Button>
          </Link>
          <div>
            <h1 className="text-xl font-bold text-slate-900">
              {patient.first_name} {patient.last_name}
            </h1>
            <p className="text-xs text-muted-foreground">
              {patient.patient_code} · DOB: {patient.date_of_birth || "N/A"} · Email:{" "}
              {patient.email || "N/A"}
            </p>
          </div>
        </div>
        <Badge>{patient.preferred_language.toUpperCase()}</Badge>
      </div>

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-5 lg:self-start">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <User className="h-4 w-4 text-primary" /> Contact & Language
            </CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleUpdate} className="space-y-3">
              <div className="space-y-1">
                <Label htmlFor="pd-phone">Phone</Label>
                <Input
                  id="pd-phone"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="pd-lang">Preferred Language</Label>
                <select
                  id="pd-lang"
                  value={language}
                  onChange={(e) => setLanguage(e.target.value)}
                  className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                >
                  <option value="en">English</option>
                  <option value="es">Español</option>
                  <option value="hi">हिन्दी</option>
                </select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="pd-addr">Address</Label>
                <Input
                  id="pd-addr"
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                />
              </div>
              <Button type="submit" size="sm" disabled={saving}>
                {saving ? "Saving..." : "Update Patient Info"}
              </Button>
            </form>
          </CardContent>
        </Card>

        <div className="space-y-4 lg:col-span-7">
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Journeys & Audit Trail ({journeys.length})</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              {!latestJourney ? (
                <p className="text-muted-foreground">No journeys recorded.</p>
              ) : (
                <>
                  {canOverride && (
                    <div className="space-y-2 rounded-md border bg-slate-50 p-3">
                      <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                        <ShieldAlert className="h-4 w-4 text-amber-600" />
                        Authorised Staff Stage Override
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <select
                          aria-label="Override target stage"
                          value={overrideStage}
                          onChange={(e) => setOverrideStage(e.target.value as JourneyStage)}
                          className="h-9 rounded-md border border-input bg-background px-2 text-xs"
                        >
                          {ALL_STAGES.map((st) => (
                            <option key={st} value={st}>
                              {st}
                            </option>
                          ))}
                        </select>
                        <Input
                          placeholder="Mandatory override audit reason (min 5 chars)"
                          value={overrideReason}
                          onChange={(e) => setOverrideReason(e.target.value)}
                          className="h-9 flex-1"
                        />
                        <Button
                          size="sm"
                          disabled={overrideReason.trim().length < 5}
                          onClick={() => handleOverride(latestJourney.journey.id)}
                        >
                          Apply Override
                        </Button>
                      </div>
                    </div>
                  )}

                  {journeys.map((j) => (
                    <div key={j.journey.id} className="space-y-2 rounded border p-3">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold">
                          Started {new Date(j.journey.created_at).toLocaleString()}
                        </span>
                        <div className="flex gap-1.5">
                          <Badge variant="outline">{j.journey.status}</Badge>
                          <Badge>{j.journey.current_stage}</Badge>
                        </div>
                      </div>
                      <div className="space-y-1">
                        {j.events.map((ev) => (
                          <div key={ev.id} className="flex justify-between text-[11px] text-slate-600">
                            <span>
                              [{ev.event_type}] {ev.from_stage || "START"} → {ev.to_stage} (
                              {ev.trigger_source})
                              {ev.notes ? ` — ${ev.notes}` : ""}
                            </span>
                            <span>{new Date(ev.created_at).toLocaleTimeString()}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">
                Clinical & Operational Summary ({appointments.length} appts · {registrations.length}{" "}
                regs · {visits.length} visits · {followUps.length} follow-ups)
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              {appointments.map((a) => (
                <div key={a.id} className="flex justify-between rounded border p-2">
                  <span>Appointment: {new Date(a.scheduled_at).toLocaleString()}</span>
                  <Badge variant="outline">{a.status}</Badge>
                </div>
              ))}
              {visits.map((v) => (
                <div key={v.id} className="flex justify-between rounded border p-2">
                  <span>Visit: {new Date(v.check_in_at).toLocaleString()}</span>
                  <Badge variant="outline">{v.status}</Badge>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
