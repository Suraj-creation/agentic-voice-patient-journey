import { Check, FileText, X } from "lucide-react";
import React, { useCallback, useEffect, useState } from "react";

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
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/context/AuthContext";
import type { DischargeRead, PatientRead, VisitRead } from "@/types/api";

export function StaffDischargePage() {
  const { user } = useAuth();
  const [discharges, setDischarges] = useState<DischargeRead[]>([]);
  const [visits, setVisits] = useState<VisitRead[]>([]);
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [selectedVisitId, setSelectedVisitId] = useState("");
  const [instructions, setInstructions] = useState("");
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

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Discharge Management</h1>
        <p className="text-xs text-muted-foreground">
          Clinical staff draft discharge instructions; doctors or admins approve final release.
        </p>
      </div>

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-5 lg:self-start">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <FileText className="h-4 w-4 text-primary" /> Create Discharge Record
            </CardTitle>
          </CardHeader>
          <CardContent>
            {!canCreate ? (
              <p className="text-xs text-muted-foreground">
                Clinical staff role (nurse/doctor/admin) required to draft discharge instructions.
              </p>
            ) : (
              <form onSubmit={handleCreate} className="space-y-3">
                <div className="space-y-1">
                  <Label htmlFor="dis-visit">Active Visit</Label>
                  <select
                    id="dis-visit"
                    value={selectedVisitId}
                    onChange={(e) => setSelectedVisitId(e.target.value)}
                    className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                  >
                    {openVisits.length === 0 ? (
                      <option value="">No open visits available</option>
                    ) : (
                      openVisits.map((v) => {
                        const pt = patientMap.get(v.patient_id);
                        return (
                          <option key={v.id} value={v.id}>
                            {pt ? `${pt.first_name} ${pt.last_name}` : v.patient_id} ·{" "}
                            {new Date(v.check_in_at).toLocaleTimeString()}
                          </option>
                        );
                      })
                    )}
                  </select>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="dis-instr">Discharge Instructions</Label>
                  <Textarea
                    id="dis-instr"
                    required
                    minLength={3}
                    value={instructions}
                    onChange={(e) => setInstructions(e.target.value)}
                    placeholder="Rest, hydrate, and follow up in 2 weeks..."
                  />
                </div>
                <Button type="submit" disabled={submitting || !selectedVisitId} className="w-full">
                  {submitting ? "Saving..." : "Create Draft Discharge"}
                </Button>
              </form>
            )}
          </CardContent>
        </Card>

        <div className="space-y-3 lg:col-span-7">
          {discharges.length === 0 ? (
            <EmptyState
              title="No Discharge Records"
              description="Drafted and approved discharge summaries will appear here."
            />
          ) : (
            discharges.map((dis) => {
              const visit = visitMap.get(dis.visit_id);
              const pt = visit ? patientMap.get(visit.patient_id) : undefined;
              return (
                <Card key={dis.id}>
                  <CardHeader className="pb-2">
                    <CardTitle className="flex flex-wrap items-center justify-between gap-2 text-sm">
                      <span>
                        {pt ? `${pt.first_name} ${pt.last_name} (${pt.patient_code})` : dis.visit_id}
                      </span>
                      <Badge
                        variant={
                          dis.approval_status === "approved"
                            ? "success"
                            : dis.approval_status === "rejected"
                              ? "destructive"
                              : "warning"
                        }
                      >
                        {dis.approval_status}
                      </Badge>
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3 text-xs">
                    <p className="rounded bg-slate-50 p-3 text-slate-700">
                      {dis.approved_instructions}
                    </p>
                    {dis.approval_status === "draft" && canApprove && (
                      <div className="flex gap-2">
                        <Button
                          size="sm"
                          onClick={() => handleApprove(dis.id, "approved")}
                          className="gap-1"
                        >
                          <Check className="h-3.5 w-3.5" /> Approve Discharge
                        </Button>
                        <Button
                          size="sm"
                          variant="destructive"
                          onClick={() => handleApprove(dis.id, "rejected")}
                          className="gap-1"
                        >
                          <X className="h-3.5 w-3.5" /> Reject
                        </Button>
                      </div>
                    )}
                  </CardContent>
                </Card>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
