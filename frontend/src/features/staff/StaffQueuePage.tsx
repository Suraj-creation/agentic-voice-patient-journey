import { Megaphone, Play, Ticket, UserCheck } from "lucide-react";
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
import type {
  DepartmentRead,
  PatientRead,
  QueueBoardItemRead,
  QueueStatus,
  VisitRead,
} from "@/types/api";

export function StaffQueuePage() {
  const [departments, setDepartments] = useState<DepartmentRead[]>([]);
  const [selectedDeptId, setSelectedDeptId] = useState("");
  const [board, setBoard] = useState<QueueBoardItemRead[]>([]);
  const [visits, setVisits] = useState<VisitRead[]>([]);
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [checkInPatientId, setCheckInPatientId] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setError(null);
    try {
      const [depts, vs, pts] = await Promise.all([
        api.departments.list(),
        api.visits.list(),
        api.patients.search(),
      ]);
      setDepartments(depts);
      setVisits(vs);
      setPatients(pts);

      const deptId = selectedDeptId || depts[0]?.id || "";
      if (!selectedDeptId && deptId) setSelectedDeptId(deptId);
      if (!checkInPatientId && pts[0]) setCheckInPatientId(pts[0].id);

      if (deptId) {
        const qBoard = await api.queue.departmentBoard(deptId);
        setBoard(qBoard);
      } else {
        setBoard([]);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load queue data.");
    } finally {
      setLoading(false);
    }
  }, [selectedDeptId, checkInPatientId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleWalkInCheckIn = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!checkInPatientId) return;
    setError(null);
    setSuccess(null);
    try {
      const visit = await api.visits.checkIn({ patient_id: checkInPatientId });
      if (selectedDeptId) {
        const entry = await api.queue.createEntry({
          visit_id: visit.id,
          department_id: selectedDeptId,
        });
        setSuccess(`Checked in and issued queue ticket ${entry.ticket_code}.`);
      } else {
        setSuccess("Checked in patient.");
      }
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Check-in failed.");
    }
  };

  const handleAssignTicket = async (visitId: string) => {
    if (!selectedDeptId) return;
    setError(null);
    setSuccess(null);
    try {
      const entry = await api.queue.createEntry({
        visit_id: visitId,
        department_id: selectedDeptId,
      });
      setSuccess(`Assigned ticket ${entry.ticket_code}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not assign queue ticket.");
    }
  };

  const handleStatusChange = async (queueId: string, status: QueueStatus) => {
    setError(null);
    setSuccess(null);
    try {
      await api.queue.updateStatus(queueId, status);
      setSuccess(`Updated queue status to ${status}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update queue status.");
    }
  };

  const handleCallNext = async () => {
    if (!selectedDeptId) return;
    setError(null);
    setSuccess(null);
    try {
      const next = await api.queue.callNext(selectedDeptId);
      setSuccess(`Called next waiting patient: ticket ${next.ticket_code}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "No waiting tickets to call.");
    }
  };

  if (loading) return <LoadingState message="Loading department queue..." />;

  const patientMap = new Map(patients.map((p) => [p.id, p]));
  const queuedVisitIds = new Set(board.map((b) => b.visit_id).filter(Boolean));
  const waitingCheckIns = visits.filter(
    (v) => v.status === "checked_in" && !queuedVisitIds.has(v.id)
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Queue Management</h1>
          <p className="text-xs text-muted-foreground">
            Check in arrived patients, issue sequential queue tickets, and call next in line.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Select department"
            value={selectedDeptId}
            onChange={(e) => setSelectedDeptId(e.target.value)}
            className="h-9 rounded-md border border-input bg-background px-3 text-xs"
          >
            {departments.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name} ({d.code})
              </option>
            ))}
          </select>
          <Button
            size="sm"
            variant="outline"
            disabled={!selectedDeptId}
            onClick={handleCallNext}
            className="gap-1.5"
          >
            <Megaphone className="h-3.5 w-3.5" /> Call Next Waiting
          </Button>
        </div>
      </div>

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-4 lg:self-start">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <UserCheck className="h-4 w-4 text-primary" /> Quick Check-In & Ticket
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <form onSubmit={handleWalkInCheckIn} className="space-y-3">
              <select
                aria-label="Patient to check in"
                value={checkInPatientId}
                onChange={(e) => setCheckInPatientId(e.target.value)}
                className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
              >
                {patients.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.first_name} {p.last_name} ({p.patient_code})
                  </option>
                ))}
              </select>
              <Button type="submit" size="sm" className="w-full" disabled={!checkInPatientId}>
                Check In & Issue Ticket
              </Button>
            </form>

            {waitingCheckIns.length > 0 && (
              <div className="space-y-2 border-t pt-3 text-xs">
                <div className="font-semibold text-slate-800">
                  Checked-In Without Ticket ({waitingCheckIns.length})
                </div>
                {waitingCheckIns.map((v) => {
                  const pt = patientMap.get(v.patient_id);
                  return (
                    <div key={v.id} className="flex items-center justify-between rounded border p-2">
                      <span>{pt ? `${pt.first_name} ${pt.last_name}` : v.patient_id}</span>
                      <Button size="sm" variant="outline" onClick={() => handleAssignTicket(v.id)}>
                        Issue Ticket
                      </Button>
                    </div>
                  );
                })}
              </div>
            )}
          </CardContent>
        </Card>

        <div className="space-y-3 lg:col-span-8">
          {board.length === 0 ? (
            <EmptyState
              title="Queue Is Clear"
              description="No waiting or active queue tickets in this department today."
            />
          ) : (
            <div className="grid gap-3 sm:grid-cols-2">
              {board.map((item) => (
                <Card key={item.queue_id}>
                  <CardContent className="space-y-3 p-4 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="flex items-center gap-1.5 text-base font-bold text-slate-900">
                        <Ticket className="h-4 w-4 text-primary" />
                        {item.ticket_code}
                      </span>
                      <Badge>{item.status}</Badge>
                    </div>
                    <div className="text-muted-foreground">
                      Queue #{item.queue_number} · Ahead: {item.position_ahead} · Est. ~
                      {item.estimated_wait_minutes} min (simulated)
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => handleStatusChange(item.queue_id, "called")}
                        className="gap-1"
                      >
                        <Megaphone className="h-3 w-3" /> Call
                      </Button>
                      <Button
                        size="sm"
                        onClick={() => handleStatusChange(item.queue_id, "serving")}
                        className="gap-1"
                      >
                        <Play className="h-3 w-3" /> Serve
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => handleStatusChange(item.queue_id, "completed")}
                      >
                        Complete
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => handleStatusChange(item.queue_id, "skipped")}
                      >
                        Skip
                      </Button>
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
