import { Search, Users } from "lucide-react";
import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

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
import { Badge } from "@/components/ui/badge";
import { Button, ButtonLink } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import type { PatientRead } from "@/types/api";

const LANGUAGE_NAMES: Record<string, string> = { en: "English", es: "Spanish", hi: "Hindi" };

export function StaffPatientDirectoryPage() {
  const [query, setQuery] = useState("");
  const [searched, setSearched] = useState("");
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
      setSearched(searchText?.trim() ?? "");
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
      setSuccess(`Walk-in patient created with patient code ${created.patient_code}.`);
      await loadPatients(query);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not create patient.");
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Patient directory"
        description="Find a patient record or register a walk-in patient."
      />

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-4 lg:col-span-8">
          <form onSubmit={handleSearch} className="flex gap-2">
            <Input
              aria-label="Search patients"
              placeholder="Search by patient code, name, email or phone"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <Button type="submit" variant="outline" className="gap-1.5">
              <Search className="h-4 w-4" aria-hidden="true" /> Search
            </Button>
          </form>

          {loading ? (
            <ListSkeleton rows={5} label="Searching patients" />
          ) : patients.length === 0 ? (
            <EmptyState
              icon={Users}
              title={searched ? "No patients match this search" : "No patients on record yet"}
              description={
                searched
                  ? "Check the spelling or try a patient code, phone number or email instead."
                  : "Register a walk-in patient using the form to create the first record."
              }
              action={
                searched ? (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setQuery("");
                      loadPatients();
                    }}
                  >
                    Clear search
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <div className="space-y-2">
              <p className="text-sm text-ink-3" aria-live="polite">
                {patients.length} {patients.length === 1 ? "patient" : "patients"}
                {searched ? ` matching "${searched}"` : ""}
              </p>
              <DataTable caption="Patient records">
                <thead>
                  <tr>
                    <th scope="col">Patient</th>
                    <th scope="col">Contact</th>
                    <th scope="col">Language</th>
                    <th scope="col">
                      <span className="sr-only">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {patients.map((pt) => {
                    const name = `${pt.first_name} ${pt.last_name}`;
                    return (
                      <tr key={pt.id}>
                        <td>
                          <Link
                            to={`/staff/patients/${pt.id}`}
                            className="flex items-center gap-3 hover:underline"
                          >
                            <PersonAvatar name={name} size="sm" />
                            <span>
                              <span className="block font-medium text-ink">{name}</span>
                              <span className="block text-caption text-ink-3">{pt.patient_code}</span>
                            </span>
                          </Link>
                        </td>
                        <td>
                          <span className="block text-ink-2">{pt.phone || "No phone"}</span>
                          <span className="block text-caption text-ink-3">{pt.email || "No email"}</span>
                        </td>
                        <td>
                          <Badge variant="outline">
                            {LANGUAGE_NAMES[pt.preferred_language] ?? pt.preferred_language.toUpperCase()}
                          </Badge>
                        </td>
                        <td className="text-right">
                          <ButtonLink
                            to={`/staff/patients/${pt.id}`}
                            size="sm"
                            variant="outline"
                            aria-label={`Open record for ${name}`}
                          >
                            Open
                          </ButtonLink>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </DataTable>
            </div>
          )}
        </div>

        <SectionCard
          title="Register walk-in patient"
          description="Creates a patient record you can book and check in straight away."
          className="lg:col-span-4 lg:self-start"
        >
          <form onSubmit={handleCreateWalkIn} className="space-y-3">
            <Field id="wi-first" label="First name" required>
              <Input required value={firstName} onChange={(e) => setFirstName(e.target.value)} />
            </Field>
            <Field id="wi-last" label="Last name" required>
              <Input required value={lastName} onChange={(e) => setLastName(e.target.value)} />
            </Field>
            <Field id="wi-phone" label="Phone (optional)">
              <Input value={phone} onChange={(e) => setPhone(e.target.value)} />
            </Field>
            <Field id="wi-lang" label="Preferred language">
              <Select value={language} onChange={(e) => setLanguage(e.target.value)}>
                <option value="en">English</option>
                <option value="es">Español</option>
                <option value="hi">हिन्दी</option>
              </Select>
            </Field>
            <Button type="submit" disabled={creating} className="w-full">
              {creating ? "Creating..." : "Create patient"}
            </Button>
          </form>
        </SectionCard>
      </div>
    </div>
  );
}
