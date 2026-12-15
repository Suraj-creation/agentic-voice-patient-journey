import { Check, FileText, X } from "lucide-react";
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
import { PersonAvatar } from "@/components/common/PersonAvatar";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/context/AuthContext";
import { formatHospitalDateTimeShort, formatHospitalTime } from "@/lib/hospitalTime";
import type { DischargeRead, PatientRead, VisitRead } from "@/types/api";

export function StaffDischargePage() {
  const { user } = useAuth();
  const [discharges, setDischarges] = useState<DischargeRead[]>([]);
  const [visits, setVisits] = useState<VisitRead[]>([]);
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [selectedVisitId, setSelectedVisitId] = useState("");
  const [instructions, setInstructions] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const canCreate =
    user?.role === "nurse" || user?.role === "doctor" || user?.role === "admin";
  const canApprove = user?.role === "doctor" || user?.role === "admin";

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [disList, vs, pts] = await Promise.all([
        api.discharge.list(),
        api.visits.list(),
        api.patients.search(),
      ]);
      setDischarges(disList);
      setVisits(vs);
      setPatients(pts);
      const disVisitIds = new Set(disList.map((d) => d.visit_id));
      const eligible = vs.find(
        (v) => v.status !== "discharged" && v.status !== "cancelled" && !disVisitIds.has(v.id)
      );
      setSelectedVisitId(eligible?.id || "");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load discharge records.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedVisitId) return;
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      await api.discharge.create({
        visit_id: selectedVisitId,
        approved_instructions: instructions.trim(),
      });
      setInstructions("");
      setSuccess("Draft discharge instructions created.");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not create discharge.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleApprove = async (dischargeId: string, status: "approved" | "rejected") => {
    setError(null);
    setSuccess(null);
    try {
      await api.discharge.approve(dischargeId, { approval_status: status });
      setSuccess(`Discharge marked as ${status}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not approve discharge.");
    }
  };

  if (loading) return <LoadingState message="Loading discharge records..." />;

  const visitMap = new Map(visits.map((v) => [v.id, v]));
  const patientMap = new Map(patients.map((p) => [p.id, p]));
  const existingVisitIds = new Set(discharges.map((d) => d.visit_id));
  const openVisits = visits.filter(
    (v) => v.status !== "discharged" && v.status !== "cancelled" && !existingVisitIds.has(v.id)
  );
  const rows = discharges.filter((d) => !statusFilter || d.approval_status === statusFilter);
  const draftsInView = rows.filter((d) => d.approval_status === "draft").length;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Discharge"
        description="Clinical staff draft discharge instructions; doctors or admins approve the final release."
        actions={
          <div className="w-44">
            <Select
              aria-label="Filter discharge records by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="">All statuses</option>
              <option value="draft">Draft</option>
              <option value="approved">Approved</option>
              <option value="rejected">Rejected</option>
            </Select>
          </div>
        }
      />

      <ErrorAlert message={error} />
      {error && (
        <Button variant="outline" size="sm" onClick={loadData}>
          Retry
        </Button>
      )}
      <SuccessAlert message={success} />

      <div className="grid gap-6 lg:grid-cols-12">
        <SectionCard
          title="Create discharge record"
          description="Draft instructions for a patient who is still in the hospital."
          className="lg:col-span-5 lg:self-start"
        >
          {!canCreate ? (
            <p className="text-sm text-ink-3">
              Only nurses, doctors and admins can draft discharge instructions. You can still review the records on this page.
            </p>
          ) : (
            <form onSubmit={handleCreate} className="space-y-3">
              <Field
                id="dis-visit"
                label="Active visit"
                hint={openVisits.length === 0 ? "Every current visit already has a discharge record." : undefined}
              >
                <Select value={selectedVisitId} onChange={(e) => setSelectedVisitId(e.target.value)}>
                  {openVisits.length === 0 ? (
                    <option value="">No open visits available</option>
                  ) : (
                    openVisits.map((v) => {
                      const pt = patientMap.get(v.patient_id);
                      return (
                        <option key={v.id} value={v.id}>
                          {pt ? `${pt.first_name} ${pt.last_name}` : "Unknown patient"} · checked in{" "}
                          {formatHospitalTime(v.check_in_at)}
                        </option>
                      );
                    })
                  )}
                </Select>
              </Field>
              <Field id="dis-instr" label="Discharge instructions">
                <Textarea
                  required
                  minLength={3}
                  value={instructions}
                  onChange={(e) => setInstructions(e.target.value)}
                  placeholder="Rest, hydrate, and follow up in 2 weeks..."
                />
              </Field>
              <Button type="submit" disabled={submitting || !selectedVisitId} className="w-full">
                {submitting ? "Saving..." : "Create Draft Discharge"}
              </Button>
            </form>
          )}
        </SectionCard>

        <div className="space-y-3 lg:col-span-7">
          {rows.length === 0 ? (
            <EmptyState
              icon={FileText}
              title={statusFilter ? "No records with this status" : "No discharge records yet"}
              description={
                statusFilter
                  ? "Choose another status to see other records."
                  : "Drafted and approved discharge summaries will appear here."
              }
              action={
                statusFilter ? (
                  <Button variant="outline" size="sm" onClick={() => setStatusFilter("")}>
                    Show all
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <>
              <p className="text-sm text-ink-3" aria-live="polite">
                {rows.length} {rows.length === 1 ? "record" : "records"}
                {draftsInView > 0 && `, ${draftsInView} awaiting approval`}
              </p>
              {rows.map((dis) => {
                const visit = visitMap.get(dis.visit_id);
                const pt = visit ? patientMap.get(visit.patient_id) : undefined;
                const name = pt ? `${pt.first_name} ${pt.last_name}` : "Unknown patient";
                return (
                  <article key={dis.id} className="rounded-xl border border-line bg-surface">
                    <header className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
                      <div className="flex items-center gap-3">
                        <PersonAvatar name={name} />
                        <div>
                          <h2 className="text-heading text-ink">{name}</h2>
                          <p className="text-caption text-ink-3">
                            {pt ? `${pt.patient_code} · ` : ""}
                            {dis.approved_at
                              ? `${dis.approval_status === "approved" ? "Approved" : "Reviewed"} ${formatHospitalDateTimeShort(dis.approved_at)}`
                              : `Drafted ${formatHospitalDateTimeShort(dis.created_at)}`}
                          </p>
                        </div>
                      </div>
                      <StatusBadge status={dis.approval_status} />
                    </header>
                    <div className="border-t border-line px-5 py-4">
                      <p className="whitespace-pre-wrap text-sm text-ink-2">{dis.approved_instructions}</p>
                    </div>
                    {dis.approval_status === "draft" && canApprove && (
                      <footer className="flex flex-wrap gap-2 border-t border-line px-5 py-3">
                        <Button
                          size="sm"
                          onClick={() => handleApprove(dis.id, "approved")}
                          className="gap-1"
                        >
                          <Check className="h-3.5 w-3.5" aria-hidden="true" /> Approve Discharge
                        </Button>
                        <Button
                          size="sm"
                          variant="destructive"
                          onClick={() => handleApprove(dis.id, "rejected")}
                          className="gap-1"
                        >
                          <X className="h-3.5 w-3.5" aria-hidden="true" /> Reject
                        </Button>
                      </footer>
                    )}
                  </article>
                );
              })}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
