import { ClipboardList } from "lucide-react";
import React, { useCallback, useEffect, useState } from "react";

import { ApiError, api } from "@/api/client";
import {
  EmptyState,
  ErrorAlert,
  LoadingState,
  SuccessAlert,
} from "@/components/common/FeedbackStates";
import { Field } from "@/components/common/Field";
import { PageHeader } from "@/components/common/PageHeader";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { formatHospitalDateTimeShort } from "@/lib/hospitalTime";
import type { PatientJourneyRead, RegistrationRead } from "@/types/api";

const CONSENT_ERROR = "Please confirm your consent to continue.";

function phoneProblem(value: string): string | null {
  const v = value.trim();
  if (!v) return "Enter a phone number we can reach in an emergency.";
  if (!/^[+\d\s\-()]+$/.test(v)) return "Use digits only, with optional +, spaces or dashes.";
  const digits = v.replace(/\D/g, "").length;
  return digits < 7 || digits > 15 ? "Enter a valid phone number (7 to 15 digits)." : null;
}

export function RegistrationFormPage() {
  const [registrations, setRegistrations] = useState<RegistrationRead[]>([]);
  const [journey, setJourney] = useState<PatientJourneyRead | null>(null);
  const [emergencyContactName, setEmergencyContactName] = useState("");
  const [emergencyContactPhone, setEmergencyContactPhone] = useState("");
  const [insuranceProvider, setInsuranceProvider] = useState("");
  const [policyNo, setPolicyNo] = useState("");
  const [notes, setNotes] = useState("");
  const [consent, setConsent] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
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

  const nameError = emergencyContactName.trim() ? null : "Enter your emergency contact's name.";
  const phoneError = phoneProblem(emergencyContactPhone);
  const consentError = consent ? null : CONSENT_ERROR;
  const show = attempted;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setAttempted(true);
    setSuccess(null);
    if (nameError || phoneError || consentError) {
      setError(null);
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      await api.registrations.submit({
        journey_id: journey?.id || null,
        submitted_info: {
          emergency_contact_name: emergencyContactName.trim(),
          emergency_contact_phone: emergencyContactPhone.trim(),
          insurance_provider: insuranceProvider.trim() || "Self-pay",
          synthetic_policy_number: policyNo.trim(),
          notes: notes.trim(),
          consent_accepted: consent,
        },
      });
      setSuccess("Registration submitted for hospital staff verification.");
      setNotes("");
      setAttempted(false);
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
      <PageHeader
        title="Pre-registration"
        description="Share a few details before you arrive so check-in is quick. Hospital staff will verify them."
      />

      {error && (
        <div className="space-y-2">
          <ErrorAlert message={error} />
          {registrations.length === 0 && (
            <Button size="sm" variant="outline" onClick={loadData}>
              Retry
            </Button>
          )}
        </div>
      )}
      <SuccessAlert message={success} />

      <div className="grid gap-6 lg:grid-cols-12">
        <form onSubmit={handleSubmit} noValidate className="space-y-5 lg:col-span-7">
          <SectionCard title="Emergency contact" description="Someone we can call if we cannot reach you.">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field id="em-name" label="Full name" required error={show ? nameError : null}>
                <Input
                  autoComplete="off"
                  value={emergencyContactName}
                  onChange={(e) => setEmergencyContactName(e.target.value)}
                  placeholder="e.g. Anita Sharma"
                />
              </Field>
              <Field id="em-phone" label="Phone number" required error={show ? phoneError : null}>
                <Input
                  type="tel"
                  inputMode="tel"
                  autoComplete="off"
                  value={emergencyContactPhone}
                  onChange={(e) => setEmergencyContactPhone(e.target.value)}
                  placeholder="+91 98765 43210"
                />
              </Field>
            </div>
          </SectionCard>

          <SectionCard title="Insurance" description="Leave blank if you will be paying yourself.">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field id="ins-prov" label="Insurance provider" hint="Defaults to Self-pay.">
                <Input
                  value={insuranceProvider}
                  onChange={(e) => setInsuranceProvider(e.target.value)}
                  placeholder="Self-pay"
                />
              </Field>
              <Field id="ins-pol" label="Policy number">
                <Input
                  value={policyNo}
                  onChange={(e) => setPolicyNo(e.target.value)}
                  placeholder="Optional"
                />
              </Field>
            </div>
          </SectionCard>

          <SectionCard title="Notes & consent">
            <div className="space-y-4">
              <Field
                id="reg-notes"
                label="Arrival or accessibility notes"
                hint="For example language help or wheelchair access."
              >
                <Textarea
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Optional"
                />
              </Field>

              <div>
                <label
                  htmlFor="reg-consent"
                  className="flex cursor-pointer items-start gap-3 rounded-lg border border-line bg-surface-2 p-3.5 text-sm text-ink-2"
                >
                  <input
                    id="reg-consent"
                    type="checkbox"
                    checked={consent}
                    onChange={(e) => setConsent(e.target.checked)}
                    aria-invalid={show && consentError ? true : undefined}
                    aria-describedby={show && consentError ? "reg-consent-error" : undefined}
                    className="mt-0.5 h-5 w-5 shrink-0"
                  />
                  <span>
                    I confirm the details I entered are correct and consent to the hospital
                    verifying them.
                  </span>
                </label>
                {show && consentError && (
                  <p id="reg-consent-error" role="alert" className="mt-1.5 text-caption text-danger-ink">
                    {consentError}
                  </p>
                )}
              </div>
            </div>
          </SectionCard>

          <Button type="submit" size="lg" disabled={submitting} className="w-full sm:w-auto">
            {submitting ? "Submitting..." : "Submit Registration"}
          </Button>
        </form>

        <aside className="space-y-3 lg:col-span-5" aria-labelledby="reg-history-heading">
          <h2 id="reg-history-heading" className="text-heading text-ink">
            Your submissions
          </h2>
          {registrations.length === 0 ? (
            <EmptyState
              icon={ClipboardList}
              title="Nothing submitted yet"
              description="Once you submit the form, its verification status will show up here."
            />
          ) : (
            registrations.map((reg) => (
              <article key={reg.id} className="space-y-2 rounded-xl border border-line bg-surface p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm font-semibold text-ink">
                    {formatHospitalDateTimeShort(reg.created_at)}
                  </p>
                  <StatusBadge status={reg.verification_status} />
                </div>
                <p className="text-sm text-ink-3">
                  Insurance: {String(reg.submitted_info.insurance_provider || "Self-pay")}
                </p>
                {reg.rejection_reason && (
                  <div className="rounded-lg border border-danger-line bg-danger-soft p-3 text-sm text-danger-ink">
                    <span className="font-semibold">Reason: </span>
                    {reg.rejection_reason}
                  </div>
                )}
              </article>
            ))
          )}
        </aside>
      </div>
    </div>
  );
}
