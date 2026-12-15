import React, { useEffect, useState } from "react";

import { ApiError, api } from "@/api/client";
import { ErrorAlert, LoadingState, SuccessAlert } from "@/components/common/FeedbackStates";
import { Field } from "@/components/common/Field";
import { PageHeader } from "@/components/common/PageHeader";
import { PersonAvatar } from "@/components/common/PersonAvatar";
import { SectionCard } from "@/components/common/SectionCard";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { hospitalToday } from "@/lib/hospitalTime";
import type { PatientRead } from "@/types/api";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function PatientProfilePage() {
  const [existing, setExisting] = useState<PatientRead | null>(null);
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [dob, setDob] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [preferredLanguage, setPreferredLanguage] = useState("en");
  const [address, setAddress] = useState("");
  const [attempted, setAttempted] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    api.patients
      .me()
      .then((pt) => {
        setExisting(pt);
        setFirstName(pt.first_name);
        setLastName(pt.last_name);
        setDob(pt.date_of_birth || "");
        setPhone(pt.phone || "");
        setEmail(pt.email || "");
        setPreferredLanguage(pt.preferred_language);
        setAddress(pt.address || "");
      })
      .catch((err) => {
        if (!(err instanceof ApiError && err.status === 404)) {
          setError(err instanceof ApiError ? err.detail : "Failed to load profile.");
        }
      })
      .finally(() => setLoading(false));
  }, []);

  const errors = {
    first: firstName.trim() ? null : "Enter your first name.",
    last: lastName.trim() ? null : "Enter your last name.",
    dob: dob && dob > hospitalToday() ? "Date of birth cannot be in the future." : null,
    phone:
      phone.trim() &&
      (!/^[+\d\s\-()]+$/.test(phone.trim()) ||
        phone.replace(/\D/g, "").length < 7 ||
        phone.replace(/\D/g, "").length > 15)
        ? "Enter a valid phone number (7 to 15 digits)."
        : null,
    email: email.trim() && !EMAIL_RE.test(email.trim()) ? "Enter a valid email address." : null,
  };
  const hasErrors = Object.values(errors).some(Boolean);
  const show = (e: string | null) => (attempted ? e : null);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setAttempted(true);
    setError(null);
    setSuccess(null);
    if (hasErrors) return;
    setSaving(true);
    try {
      const payload = {
        first_name: firstName.trim(),
        last_name: lastName.trim(),
        date_of_birth: dob || null,
        phone: phone.trim() || null,
        email: email.trim() || null,
        preferred_language: preferredLanguage,
        address: address.trim() || null,
      };
      const saved = existing
        ? await api.patients.updateMe(payload)
        : await api.patients.create(payload);
      setExisting(saved);
      setAttempted(false);
      setSuccess("Patient profile and settings saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not save profile.");
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <LoadingState message="Loading profile..." />;

  const displayName = existing ? `${existing.first_name} ${existing.last_name}`.trim() : "";

  return (
    <div className="space-y-6">
      <PageHeader
        title="My profile"
        description="Keep your personal details, contact information and language up to date."
      />

      {existing ? (
        <div className="flex items-center gap-4 rounded-xl border border-line bg-surface p-5">
          <PersonAvatar name={displayName} size="lg" />
          <div className="min-w-0">
            <p className="text-heading text-ink">{displayName}</p>
            <p className="text-sm text-ink-3">
              Patient code <span className="font-semibold text-ink-2">{existing.patient_code}</span>
            </p>
          </div>
        </div>
      ) : (
        <div className="rounded-xl border border-brand-200 bg-brand-50 p-5">
          <p className="text-heading text-ink">Create your patient profile</p>
          <p className="text-sm text-ink-2">
            We need a few details to set you up before you can book appointments.
          </p>
        </div>
      )}

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      <form onSubmit={handleSave} noValidate className="space-y-5">
        <SectionCard title="Personal details">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field id="pf-first" label="First name" required error={show(errors.first)}>
              <Input autoComplete="given-name" value={firstName} onChange={(e) => setFirstName(e.target.value)} />
            </Field>
            <Field id="pf-last" label="Last name" required error={show(errors.last)}>
              <Input autoComplete="family-name" value={lastName} onChange={(e) => setLastName(e.target.value)} />
            </Field>
            <Field id="pf-dob" label="Date of birth" error={show(errors.dob)}>
              <Input
                type="date"
                max={hospitalToday()}
                autoComplete="bday"
                value={dob}
                onChange={(e) => setDob(e.target.value)}
              />
            </Field>
          </div>
        </SectionCard>

        <SectionCard title="Contact">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field id="pf-phone" label="Phone" error={show(errors.phone)}>
              <Input
                type="tel"
                inputMode="tel"
                autoComplete="tel"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+91 98765 43210"
              />
            </Field>
            <Field id="pf-email" label="Contact email" error={show(errors.email)}>
              <Input
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </Field>
            <Field id="pf-addr" label="Address" hint="Optional." className="sm:col-span-2">
              <Textarea
                autoComplete="street-address"
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                placeholder="House number, street, city"
              />
            </Field>
          </div>
        </SectionCard>

        <SectionCard title="Preferences">
          <div className="max-w-sm">
            <Field
              id="pf-lang"
              label="Preferred language"
              hint="Used for discharge instructions and reminders."
            >
              <Select value={preferredLanguage} onChange={(e) => setPreferredLanguage(e.target.value)}>
                <option value="en">English</option>
                <option value="hi">Hindi (हिन्दी)</option>
                <option value="kn">Kannada (ಕನ್ನಡ)</option>
                <option value="bn">Bengali (বাংলা)</option>
              </Select>
            </Field>
          </div>
        </SectionCard>

        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" size="lg" disabled={saving}>
            {saving ? "Saving..." : existing ? "Save changes" : "Create profile"}
          </Button>
          {attempted && hasErrors && (
            <p role="alert" className="text-sm text-danger-ink">
              Please fix the highlighted fields.
            </p>
          )}
        </div>
      </form>
    </div>
  );
}
