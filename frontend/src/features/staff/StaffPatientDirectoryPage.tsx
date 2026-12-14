import { Search, UserPlus, Users } from "lucide-react";
import React, { useCallback, useEffect, useState } from "react";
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
import { Label } from "@/components/ui/label";
import type { PatientRead } from "@/types/api";

export function StaffPatientDirectoryPage() {
  const [query, setQuery] = useState("");
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [phone, setPhone] = useState("");
  const [language, setLanguage] = useState("en");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadPatients = useCallback(async (searchText?: string) => {
    setLoading(true);
    setError(null);
    try {
      const items = await api.patients.search(searchText);
      setPatients(items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to search patients.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadPatients();
  }, [loadPatients]);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    loadPatients(query);
  };

  const handleCreateWalkIn = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setError(null);
    setSuccess(null);
    try {
      const created = await api.patients.create({
        first_name: firstName.trim(),
        last_name: lastName.trim(),
        phone: phone.trim() || null,
        preferred_language: language,
      });
      setFirstName("");
      setLastName("");
      setPhone("");
      setSuccess(`Created synthetic walk-in patient ${created.patient_code}.`);
      await loadPatients(query);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not create patient.");
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Patient Directory</h1>
        <p className="text-xs text-muted-foreground">
          Search synthetic patient records or register a walk-in patient profile.
        </p>
      </div>

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-4 lg:col-span-8">
          <form onSubmit={handleSearch} className="flex gap-2">
            <Input
              aria-label="Search patients"
              placeholder="Search by patient code, name, email, or phone..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <Button type="submit" variant="outline" className="gap-1.5">
              <Search className="h-4 w-4" /> Search
            </Button>
          </form>

          {loading ? (
            <LoadingState message="Searching patients..." />
          ) : patients.length === 0 ? (
            <EmptyState
              title="No Patients Matched"
              description="Try another search query or create a synthetic walk-in patient."
            />
          ) : (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center gap-2 text-sm">
                  <Users className="h-4 w-4 text-primary" /> Results ({patients.length})
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                {patients.map((pt) => (
                  <Link
                    key={pt.id}
                    to={`/staff/patients/${pt.id}`}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-md border p-3 transition-colors hover:bg-slate-50"
                  >
                    <div>
                      <div className="font-semibold text-slate-900">
                        {pt.first_name} {pt.last_name}
                      </div>
                      <div className="text-muted-foreground">
                        {pt.patient_code} · {pt.email || "No email"} · {pt.phone || "No phone"}
                      </div>
                    </div>
                    <Badge variant="outline">{pt.preferred_language.toUpperCase()}</Badge>
                  </Link>
                ))}
              </CardContent>
            </Card>
          )}
        </div>

        <Card className="lg:col-span-4 lg:self-start">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <UserPlus className="h-4 w-4 text-primary" /> Register Walk-In Patient
            </CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleCreateWalkIn} className="space-y-3">
              <div className="space-y-1">
                <Label htmlFor="wi-first">First Name</Label>
                <Input
                  id="wi-first"
                  required
                  value={firstName}
                  onChange={(e) => setFirstName(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="wi-last">Last Name</Label>
                <Input
                  id="wi-last"
                  required
                  value={lastName}
                  onChange={(e) => setLastName(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="wi-phone">Phone (Optional)</Label>
                <Input
                  id="wi-phone"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="wi-lang">Language</Label>
                <select
                  id="wi-lang"
                  value={language}
                  onChange={(e) => setLanguage(e.target.value)}
                  className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                >
                  <option value="en">English</option>
                  <option value="es">Español</option>
                  <option value="hi">हिन्दी</option>
                </select>
              </div>
              <Button type="submit" disabled={creating} className="w-full">
                {creating ? "Creating..." : "Create Synthetic Patient"}
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
