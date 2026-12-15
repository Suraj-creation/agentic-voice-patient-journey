import { Megaphone, Play, RefreshCw, Ticket, UserCheck } from "lucide-react";
import React, { useCallback, useEffect, useState } from "react";

import { ApiError, api } from "@/api/client";
import { DataTable } from "@/components/common/DataTable";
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
import { StatGrid, StatTile } from "@/components/common/StatTile";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { formatHospitalTime } from "@/lib/hospitalTime";
import { cn } from "@/lib/utils";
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
  const [refreshing, setRefreshing] = useState(false);
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setError(null);
    setRefreshing(true);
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
      setUpdatedAt(new Date().toISOString());
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load queue data.");
    } finally {
      setLoading(false);
      setRefreshing(false);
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
      setSuccess(`Ticket marked ${status}.`);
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
  const visitMap = new Map(visits.map((v) => [v.id, v]));
  const queuedVisitIds = new Set(board.map((b) => b.visit_id).filter(Boolean));
  const waitingCheckIns = visits.filter(
    (v) => v.status === "checked_in" && !queuedVisitIds.has(v.id)
  );

  const countOf = (s: QueueStatus) => board.filter((b) => b.status === s).length;
  const nameForVisit = (visitId: string | null) => {
    const visit = visitId ? visitMap.get(visitId) : undefined;
    const pt = visit ? patientMap.get(visit.patient_id) : undefined;
    return pt ? { name: `${pt.first_name} ${pt.last_name}`, code: pt.patient_code } : null;
  };
  const actions: { status: QueueStatus; label: string; variant: "outline" | "default" | "secondary" | "ghost"; icon?: typeof Play }[] = [
    { status: "called", label: "Call", variant: "outline", icon: Megaphone },
    { status: "serving", label: "Serve", variant: "default", icon: Play },
    { status: "completed", label: "Complete", variant: "secondary" },
    { status: "skipped", label: "Skip", variant: "ghost" },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Queue"
        description="Check in arrived patients, issue tickets in order, and call the next person in line."
        actions={
          <>
            {updatedAt && (
              <span className="text-caption text-ink-3">Updated {formatHospitalTime(updatedAt)}</span>
            )}
            <Button
              variant="ghost"
              size="sm"
              onClick={loadData}
              disabled={refreshing}
              aria-label="Refresh queue"
              className="gap-1.5"
            >
              <RefreshCw className={cn("h-3.5 w-3.5", refreshing && "animate-spin")} aria-hidden="true" />
              Refresh
            </Button>
            <div className="w-56">
              <Select
                aria-label="Select department"
                value={selectedDeptId}
                onChange={(e) => setSelectedDeptId(e.target.value)}
              >
                {departments.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name} ({d.code})
                  </option>
                ))}
              </Select>
            </div>
            <Button disabled={!selectedDeptId} onClick={handleCallNext} className="gap-1.5">
              <Megaphone className="h-4 w-4" aria-hidden="true" /> Call Next Waiting
            </Button>
          </>
        }
      />

      <ErrorAlert message={error} />
      {error && (
        <Button variant="outline" size="sm" onClick={loadData}>
          Retry
        </Button>
      )}
      <SuccessAlert message={success} />

      <StatGrid>
        <StatTile label="Waiting" value={countOf("waiting")} tone={countOf("waiting") > 0 ? "warning" : "default"} />
        <StatTile label="Called" value={countOf("called")} tone={countOf("called") > 0 ? "info" : "default"} />
        <StatTile label="Being served" value={countOf("serving")} />
        <StatTile
          label="Checked in, no ticket"
          value={waitingCheckIns.length}
          hint="Across the hospital"
          tone={waitingCheckIns.length > 0 ? "warning" : "default"}
        />
      </StatGrid>

      <div className="grid gap-6 lg:grid-cols-12">
        <SectionCard
          title="Quick check-in"
          description="Check a patient in and issue a ticket for the selected department."
          className="lg:col-span-4 lg:self-start"
        >
          <form onSubmit={handleWalkInCheckIn} className="space-y-3">
            <Field id="q-patient" label="Patient">
              <Select value={checkInPatientId} onChange={(e) => setCheckInPatientId(e.target.value)}>
                {patients.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.first_name} {p.last_name} ({p.patient_code})
                  </option>
                ))}
              </Select>
            </Field>
            <Button type="submit" className="w-full gap-1.5" disabled={!checkInPatientId}>
              <UserCheck className="h-4 w-4" aria-hidden="true" /> Check In & Issue Ticket
            </Button>
          </form>

          {waitingCheckIns.length > 0 && (
            <div className="mt-5 space-y-2 border-t border-line pt-4">
              <h3 className="text-sm font-semibold text-ink">
                Checked in without a ticket ({waitingCheckIns.length})
              </h3>
              <ul className="space-y-2">
                {waitingCheckIns.map((v) => {
                  const pt = patientMap.get(v.patient_id);
                  const name = pt ? `${pt.first_name} ${pt.last_name}` : "Unknown patient";
                  return (
                    <li key={v.id} className="flex items-center justify-between gap-2">
                      <span className="flex min-w-0 items-center gap-2 text-sm text-ink">
                        <PersonAvatar name={name} size="sm" />
                        <span className="truncate">{name}</span>
                      </span>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => handleAssignTicket(v.id)}
                        aria-label={`Issue ticket for ${name}`}
                      >
                        Issue Ticket
                      </Button>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </SectionCard>

        <div className="space-y-3 lg:col-span-8">
          {board.length === 0 ? (
            <EmptyState
              icon={Ticket}
              title="Queue is clear"
              description="No waiting or active tickets in this department today. Check in a patient to issue the first ticket."
            />
          ) : (
            <>
              <p className="text-sm text-ink-3" aria-live="polite">
                {board.length} {board.length === 1 ? "ticket" : "tickets"} today
              </p>
              <DataTable caption="Department queue board">
                <thead>
                  <tr>
                    <th scope="col">Ticket</th>
                    <th scope="col">Patient</th>
                    <th scope="col">Status</th>
                    <th scope="col" className="num">Ahead</th>
                    <th scope="col" className="num">Est. wait</th>
                    <th scope="col">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {board.map((item) => {
                    const who = nameForVisit(item.visit_id);
                    return (
                      <tr key={item.queue_id}>
                        <td className="whitespace-nowrap font-semibold tabular-nums text-ink">
                          {item.ticket_code}
                        </td>
                        <td>
                          {who ? (
                            <div className="flex items-center gap-3">
                              <PersonAvatar name={who.name} size="sm" />
                              <span>
                                <span className="block font-medium text-ink">{who.name}</span>
                                <span className="block text-caption text-ink-3">{who.code}</span>
                              </span>
                            </div>
                          ) : (
                            <span className="text-ink-3">Queue #{item.queue_number}</span>
                          )}
                        </td>
                        <td>
                          <StatusBadge status={item.status} />
                        </td>
                        <td className="num">{item.position_ahead}</td>
                        <td className="num whitespace-nowrap">{item.estimated_wait_minutes} min</td>
                        <td>
                          <div className="flex flex-wrap gap-1.5">
                            {actions.map(({ status, label, variant, icon: Icon }) => (
                              <Button
                                key={status}
                                size="sm"
                                variant={variant}
                                disabled={item.status === status}
                                onClick={() => handleStatusChange(item.queue_id, status)}
                                aria-label={`${label} ticket ${item.ticket_code}`}
                                className="gap-1"
                              >
                                {Icon && <Icon className="h-3 w-3" aria-hidden="true" />}
                                {label}
                              </Button>
                            ))}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </DataTable>
              <p className="text-caption text-ink-3">
                Wait times are estimates based on the number of people ahead.
              </p>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
