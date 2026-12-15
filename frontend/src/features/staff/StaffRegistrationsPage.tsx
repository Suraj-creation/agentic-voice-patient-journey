import { Check, ClipboardCheck, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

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
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { useAuth } from "@/context/AuthContext";
import { humanize } from "@/lib/format";
import { formatHospitalDateTimeShort } from "@/lib/hospitalTime";
import type { PatientRead, RegistrationRead } from "@/types/api";

function displayValue(v: unknown): string {
  if (v === null || v === undefined || v === "") return "Not provided";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

export function StaffRegistrationsPage() {
  const { user } = useAuth();
  const [registrations, setRegistrations] = useState<RegistrationRead[]>([]);
  const [patients, setPatients] = useState<Record<string, PatientRead>>({});
  const [rejectionReasons, setRejectionReasons] = useState<Record<string, string>>({});
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const canVerify = user?.role === "receptionist" || user?.role === "admin";

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [regs, pts] = await Promise.all([api.registrations.list(), api.patients.search()]);
      setRegistrations(regs);
      const map: Record<string, PatientRead> = {};
      for (const p of pts) map[p.id] = p;
      setPatients(map);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load registrations.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleDecision = async (id: string, status: "verified" | "rejected") => {
    setBusyId(id);
    setError(null);
    setSuccess(null);
    try {
      await api.registrations.verify(id, {
        verification_status: status,
        rejection_reason:
          status === "rejected"
            ? rejectionReasons[id]?.trim() || "Incomplete registration details"
            : undefined,
      });
      setSuccess(`Registration marked as ${status}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Verification failed.");
    } finally {
      setBusyId(null);
    }
  };

  if (loading) return <LoadingState message="Loading registration queue..." />;

  const rows = registrations.filter((r) => !statusFilter || r.verification_status === statusFilter);
  const pendingInView = rows.filter((r) => r.verification_status === "pending").length;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Registrations"
        description="Review patient-submitted intake details, then approve or reject each registration."
        actions={
          <div className="w-44">
            <Select
              aria-label="Filter registrations by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="">All statuses</option>
              <option value="pending">Pending</option>
              <option value="verified">Verified</option>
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

      {rows.length === 0 ? (
        <EmptyState
          icon={ClipboardCheck}
          title={statusFilter ? "No registrations with this status" : "No registrations submitted"}
          description={
            statusFilter
              ? "Choose another status to see other registrations."
              : "Patient pre-registrations will appear here once they are submitted for verification."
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
            {rows.length} {rows.length === 1 ? "registration" : "registrations"}
            {pendingInView > 0 && `, ${pendingInView} awaiting a decision`}
          </p>
          <div className="space-y-4">
            {rows.map((reg) => {
              const pt = patients[reg.patient_id];
              const name = pt ? `${pt.first_name} ${pt.last_name}` : "Unknown patient";
              const entries = Object.entries(reg.submitted_info ?? {});
              return (
                <article key={reg.id} className="rounded-xl border border-line bg-surface">
                  <header className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
                    <div className="flex items-center gap-3">
                      <PersonAvatar name={name} />
                      <div>
                        <h2 className="text-heading text-ink">{name}</h2>
                        <p className="text-caption text-ink-3">
                          {pt ? `${pt.patient_code} · ` : ""}Submitted {formatHospitalDateTimeShort(reg.created_at)}
                        </p>
                      </div>
                    </div>
                    <StatusBadge status={reg.verification_status} />
                  </header>

                  <div className="border-t border-line px-5 py-4">
                    {entries.length === 0 ? (
                      <p className="text-sm text-ink-3">No intake details were submitted.</p>
                    ) : (
                      <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
                        {entries.map(([k, v]) => (
                          <div key={k}>
                            <dt className="text-caption text-ink-3">{humanize(k)}</dt>
                            <dd className="text-sm text-ink">{displayValue(v)}</dd>
                          </div>
                        ))}
                      </dl>
                    )}
                    {reg.verification_status === "rejected" && reg.rejection_reason && (
                      <p className="mt-4 rounded-md border border-danger-line bg-danger-soft px-3 py-2 text-sm text-danger-ink">
                        Rejected: {reg.rejection_reason}
                      </p>
                    )}
                  </div>

                  {reg.verification_status === "pending" && canVerify && (
                    <footer className="flex flex-wrap items-end gap-3 border-t border-line px-5 py-4">
                      <Button
                        size="sm"
                        disabled={busyId === reg.id}
                        onClick={() => handleDecision(reg.id, "verified")}
                        className="gap-1"
                      >
                        <Check className="h-3.5 w-3.5" aria-hidden="true" /> Approve
                      </Button>
                      <Field id={`reject-${reg.id}`} label="Rejection reason (optional)" className="min-w-[14rem] max-w-sm flex-1">
                        <Input
                          value={rejectionReasons[reg.id] || ""}
                          onChange={(e) =>
                            setRejectionReasons((prev) => ({ ...prev, [reg.id]: e.target.value }))
                          }
                        />
                      </Field>
                      <Button
                        size="sm"
                        variant="destructive"
                        disabled={busyId === reg.id}
                        onClick={() => handleDecision(reg.id, "rejected")}
                        className="gap-1"
                      >
                        <X className="h-3.5 w-3.5" aria-hidden="true" /> Reject
                      </Button>
                    </footer>
                  )}
                </article>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
