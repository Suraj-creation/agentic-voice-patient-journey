import { UserCog } from "lucide-react";
import React, { useEffect, useState } from "react";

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
import type { PatientRead } from "@/types/api";

export function PatientProfilePage() {
  const [existing, setExisting] = useState<PatientRead | null>(null);
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [dob, setDob] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [preferredLanguage, setPreferredLanguage] = useState("en");
  const [address, setAddress] = useState("");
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

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setSuccess(null);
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
      setSuccess("Patient profile and settings saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not save profile.");
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <LoadingState message="Loading profile..." />;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Patient Profile & Settings</h1>
          <p className="text-xs text-muted-foreground">
            Manage synthetic demographics, contact information, and preferred language.
          </p>
        </div>
        {existing && <Badge variant="outline">Code: {existing.patient_code}</Badge>}
      </div>

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <UserCog className="h-4 w-4 text-primary" />
            {existing ? "Update Profile" : "Create Synthetic Patient Profile"}
          </CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSave} className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <Label htmlFor="pf-first">First Name</Label>
                <Input
                  id="pf-first"
                  required
                  value={firstName}
                  onChange={(e) => setFirstName(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="pf-last">Last Name</Label>
                <Input
                  id="pf-last"
                  required
                  value={lastName}
                  onChange={(e) => setLastName(e.target.value)}
                />
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1">
                <Label htmlFor="pf-dob">Date of Birth</Label>
                <Input
                  id="pf-dob"
                  type="date"
                  value={dob}
                  onChange={(e) => setDob(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="pf-phone">Phone</Label>
                <Input
                  id="pf-phone"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="+1-555-0100"
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="pf-lang">Preferred Language</Label>
                <select
                  id="pf-lang"
                  value={preferredLanguage}
                  onChange={(e) => setPreferredLanguage(e.target.value)}
                  className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                >
                  <option value="en">English (EN)</option>
                  <option value="hi">हिन्दी (HI)</option>
                  <option value="kn">ಕನ್ನಡ (KN)</option>
                  <option value="bn">বাংলা (BN)</option>
                </select>
              </div>
            </div>

            <div className="space-y-1">
              <Label htmlFor="pf-email">Contact Email</Label>
              <Input
                id="pf-email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>

            <div className="space-y-1">
              <Label htmlFor="pf-addr">Address (Optional)</Label>
              <Textarea
                id="pf-addr"
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                placeholder="100 Synthetic Way"
              />
            </div>

            <Button type="submit" disabled={saving}>
              {saving ? "Saving..." : "Save Profile"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
