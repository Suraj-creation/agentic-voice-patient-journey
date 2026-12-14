import { Check, ClipboardCheck, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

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
import { useAuth } from "@/context/AuthContext";
import type { PatientRead, RegistrationRead } from "@/types/api";

export function StaffRegistrationsPage() {
  const { user } = useAuth();
  const [registrations, setRegistrations] = useState<RegistrationRead[]>([]);
  const [patients, setPatients] = useState<Record<string, PatientRead>>({});
  const [rejectionReasons, setRejectionReasons] = useState<Record<string, string>>({});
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

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Registration Verification</h1>
        <p className="text-xs text-muted-foreground">
          Review patient-submitted intake data and approve or reject registration.
        </p>
      </div>

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      {registrations.length === 0 ? (
        <EmptyState
          title="No Registrations Submitted"
          description="Submitted patient pre-registrations will appear here for verification."
        />
      ) : (
        <div className="space-y-3">
          {registrations.map((reg) => {
            const pt = patients[reg.patient_id];
            return (
              <Card key={reg.id}>
                <CardHeader className="pb-2">
                  <CardTitle className="flex flex-wrap items-center justify-between gap-2 text-sm">
                    <span className="flex items-center gap-2">
                      <ClipboardCheck className="h-4 w-4 text-primary" />
                      {pt ? `${pt.first_name} ${pt.last_name} (${pt.patient_code})` : reg.patient_id}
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
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-3 text-xs">
                  <div className="rounded-md bg-slate-50 p-3">
                    <pre className="whitespace-pre-wrap font-sans text-slate-700">
                      {JSON.stringify(reg.submitted_info, null, 2)}
                    </pre>
                  </div>

                  {reg.verification_status === "pending" && canVerify && (
                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        size="sm"
                        disabled={busyId === reg.id}
                        onClick={() => handleDecision(reg.id, "verified")}
                        className="gap-1"
                      >
                        <Check className="h-3.5 w-3.5" /> Approve
                      </Button>
                      <Input
                        placeholder="Rejection reason (optional)"
                        value={rejectionReasons[reg.id] || ""}
                        onChange={(e) =>
                          setRejectionReasons((prev) => ({ ...prev, [reg.id]: e.target.value }))
                        }
                        className="h-9 max-w-xs"
                      />
                      <Button
                        size="sm"
                        variant="destructive"
                        disabled={busyId === reg.id}
                        onClick={() => handleDecision(reg.id, "rejected")}
                        className="gap-1"
                      >
                        <X className="h-3.5 w-3.5" /> Reject
                      </Button>
                    </div>
                  )}
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
