import { ClipboardCheck } from "lucide-react";
import React, { useCallback, useEffect, useState } from "react";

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
import { Textarea } from "@/components/ui/textarea";
import type { PatientJourneyRead, RegistrationRead } from "@/types/api";

export function RegistrationFormPage() {
  const [registrations, setRegistrations] = useState<RegistrationRead[]>([]);
  const [journey, setJourney] = useState<PatientJourneyRead | null>(null);
  const [emergencyContactName, setEmergencyContactName] = useState("");
  const [emergencyContactPhone, setEmergencyContactPhone] = useState("");
  const [insuranceProvider, setInsuranceProvider] = useState("");
  const [syntheticPolicyNo, setSyntheticPolicyNo] = useState("");
  const [notes, setNotes] = useState("");
  const [consent, setConsent] = useState(false);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [regs, curJ] = await Promise.all([
        api.registrations.list(),
        api.journeys.current().catch(() => null),
      ]);
      setRegistrations(regs);
      setJourney(curJ);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load registrations.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!consent) {
      setError("Please accept the synthetic data and hospital intake consent.");
      return;
    }
    setError(null);
    setSuccess(null);
    setSubmitting(true);
    try {
      await api.registrations.submit({
        journey_id: journey?.id || null,
        submitted_info: {
          emergency_contact_name: emergencyContactName.trim(),
          emergency_contact_phone: emergencyContactPhone.trim(),
          insurance_provider: insuranceProvider.trim() || "Self-Pay (Synthetic)",
          synthetic_policy_number: syntheticPolicyNo.trim() || "SYN-POL-000",
          notes: notes.trim(),
          consent_accepted: consent,
        },
      });
      setSuccess("Registration submitted for hospital staff verification.");
      setNotes("");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Submission failed.");
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) return <LoadingState message="Loading registration status..." />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Patient Pre-Registration</h1>
        <p className="text-xs text-muted-foreground">
          Submit intake details (synthetic data only) ahead of your hospital arrival.
        </p>
      </div>

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-7">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <ClipboardCheck className="h-4 w-4 text-primary" /> Intake & Consent Form
            </CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <Label htmlFor="em-name">Emergency Contact Name</Label>
                  <Input
                    id="em-name"
                    required
                    value={emergencyContactName}
                    onChange={(e) => setEmergencyContactName(e.target.value)}
                    placeholder="Jane Doe"
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="em-phone">Emergency Contact Phone</Label>
                  <Input
                    id="em-phone"
                    required
                    value={emergencyContactPhone}
                    onChange={(e) => setEmergencyContactPhone(e.target.value)}
                    placeholder="+1-555-0199"
                  />
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <Label htmlFor="ins-prov">Synthetic Insurance Provider</Label>
                  <Input
                    id="ins-prov"
                    value={insuranceProvider}
                    onChange={(e) => setInsuranceProvider(e.target.value)}
                    placeholder="Synthetic Health Care"
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="ins-pol">Synthetic Policy Number</Label>
                  <Input
                    id="ins-pol"
                    value={syntheticPolicyNo}
                    onChange={(e) => setSyntheticPolicyNo(e.target.value)}
                    placeholder="POL-0001"
                  />
                </div>
              </div>

              <div className="space-y-1">
                <Label htmlFor="reg-notes">Arrival / Accessibility Notes (Optional)</Label>
                <Textarea
                  id="reg-notes"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Language assistance or wheelchair access notes..."
                />
              </div>

              <label className="flex items-start gap-2 rounded-md border bg-slate-50 p-3 text-xs text-slate-700">
                <input
                  type="checkbox"
                  checked={consent}
                  onChange={(e) => setConsent(e.target.checked)}
                  className="mt-0.5"
                />
                <span>
                  I confirm all entered details are synthetic test data and consent to hospital
                  intake verification.
                </span>
              </label>

              <Button type="submit" disabled={submitting}>
                {submitting ? "Submitting..." : "Submit Registration"}
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card className="lg:col-span-5">
          <CardHeader>
            <CardTitle className="text-base">Submitted Registrations</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {registrations.length === 0 ? (
              <p className="text-muted-foreground">No registration submissions yet.</p>
            ) : (
              registrations.map((reg) => (
                <div key={reg.id} className="space-y-1.5 rounded-md border p-3">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-900">
                      {new Date(reg.created_at).toLocaleString()}
                    </span>
                    <Badge
                      variant={
                        reg.verification_status === "verified"
                          ? "success"
                          : reg.verification_status === "rejected"
                            ? "destructive"
                            : "warning"
                      }
                    >
                      {reg.verification_status}
                    </Badge>
                  </div>
                  <div className="text-muted-foreground">
                    Provider: {String(reg.submitted_info.insurance_provider || "N/A")}
                  </div>
                  {reg.rejection_reason && (
                    <div className="rounded bg-red-50 p-2 text-red-700">
                      Reason: {reg.rejection_reason}
                    </div>
                  )}
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
