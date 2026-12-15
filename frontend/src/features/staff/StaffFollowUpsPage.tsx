import { BellOff, CalendarX2, Zap } from "lucide-react";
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
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { humanize } from "@/lib/format";
import { formatDateOnly, formatHospitalDate, hospitalToday } from "@/lib/hospitalTime";
import type {
  FollowUpRead,
  NotificationRead,
  NotificationType,
  PatientRead,
  VisitRead,
} from "@/types/api";

export function StaffFollowUpsPage() {
  const [followUps, setFollowUps] = useState<FollowUpRead[]>([]);
  const [notifications, setNotifications] = useState<NotificationRead[]>([]);
  const [visits, setVisits] = useState<VisitRead[]>([]);
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [selectedVisitId, setSelectedVisitId] = useState("");
  const [scheduledDate, setScheduledDate] = useState(hospitalToday(14));
  const [notes, setNotes] = useState("");
  const [notifPatientId, setNotifPatientId] = useState("");
  const [notifType, setNotifType] = useState<NotificationType>("general");
  const [notifMessage, setNotifMessage] = useState("");
  const [fuFilter, setFuFilter] = useState("");
  const [notifFilter, setNotifFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [fus, notifs, vs, pts] = await Promise.all([
        api.followUps.list(),
        api.notifications.list(),
        api.visits.list(),
        api.patients.search(),
      ]);
      setFollowUps(fus);
      setNotifications(notifs);
      setVisits(vs);
      setPatients(pts);
      if (!selectedVisitId && vs[0]) setSelectedVisitId(vs[0].id);
      if (!notifPatientId && pts[0]) setNotifPatientId(pts[0].id);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load follow-ups.");
    } finally {
      setLoading(false);
    }
  }, [selectedVisitId, notifPatientId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleScheduleFollowUp = async (e: React.FormEvent) => {
    e.preventDefault();
    const visit = visits.find((v) => v.id === selectedVisitId);
    if (!visit) return;
    setError(null);
    setSuccess(null);
    try {
      await api.followUps.schedule({
        patient_id: visit.patient_id,
        visit_id: visit.id,
        scheduled_date: scheduledDate,
        notes: notes.trim() || undefined,
      });
      setNotes("");
      setSuccess("Follow-up scheduled and patient reminder created.");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not schedule follow-up.");
    }
  };

  const handleSendNotification = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!notifPatientId || !notifMessage.trim()) return;
    setError(null);
    setSuccess(null);
    try {
      await api.notifications.create({
        patient_id: notifPatientId,
        notification_type: notifType,
        message: notifMessage.trim(),
        scheduled_at: new Date().toISOString(),
      });
      setNotifMessage("");
      setSuccess("Notification scheduled.");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not schedule notification.");
    }
  };

  const handleMarkDelivered = async (id: string) => {
    setError(null);
    setSuccess(null);
    try {
      await api.notifications.updateStatus(id, "delivered");
      setSuccess("Notification marked delivered.");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not update notification.");
    }
  };

  const handleDispatchScheduled = async (includeFuture: boolean) => {
    setError(null);
    setSuccess(null);
    try {
      const res = await api.notifications.dispatchDue(includeFuture);
      setSuccess(`Delivered ${res.dispatched_count} pending notification(s).`);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not dispatch notifications.");
    }
  };

  if (loading) return <LoadingState message="Loading follow-ups and notifications..." />;

  const patientMap = new Map(patients.map((p) => [p.id, p]));
  const nameOf = (id: string) => {
    const p = patientMap.get(id);
    return p ? { name: `${p.first_name} ${p.last_name}`, code: p.patient_code } : { name: "Unknown patient", code: "" };
  };
  const fuRows = followUps.filter((f) => !fuFilter || f.status === fuFilter);
  const notifRows = notifications.filter((n) => !notifFilter || n.delivery_status === notifFilter);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Follow-ups and reminders"
        description="Schedule post-visit follow-ups and manage patient notification delivery."
      />

      <ErrorAlert message={error} />
      {error && (
        <Button variant="outline" size="sm" onClick={loadData}>
          Retry
        </Button>
      )}
      <SuccessAlert message={success} />

      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="Schedule follow-up" description="A reminder is created for the patient automatically.">
          <form onSubmit={handleScheduleFollowUp} className="space-y-3">
            <Field id="fu-visit" label="Related visit">
              <Select value={selectedVisitId} onChange={(e) => setSelectedVisitId(e.target.value)}>
                {visits.length === 0 ? (
                  <option value="">No visits recorded</option>
                ) : (
                  visits.map((v) => (
                    <option key={v.id} value={v.id}>
                      {nameOf(v.patient_id).name} · {formatHospitalDate(v.check_in_at)} ({humanize(v.status)})
                    </option>
                  ))
                )}
              </Select>
            </Field>
            <Field id="fu-date" label="Follow-up date" required>
              <Input
                type="date"
                required
                value={scheduledDate}
                onChange={(e) => setScheduledDate(e.target.value)}
              />
            </Field>
            <Field id="fu-notes" label="Instructions / notes">
              <Input
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Return for blood pressure review"
              />
            </Field>
            <Button type="submit" disabled={!selectedVisitId}>
              Schedule Follow-Up
            </Button>
          </form>
        </SectionCard>

        <SectionCard title="Send patient notification" description="Goes out straight away to the patient's account.">
          <form onSubmit={handleSendNotification} className="space-y-3">
            <Field id="nt-patient" label="Patient">
              <Select value={notifPatientId} onChange={(e) => setNotifPatientId(e.target.value)}>
                {patients.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.first_name} {p.last_name} ({p.patient_code})
                  </option>
                ))}
              </Select>
            </Field>
            <Field id="nt-type" label="Category">
              <Select
                value={notifType}
                onChange={(e) => setNotifType(e.target.value as NotificationType)}
              >
                <option value="general">General</option>
                <option value="appointment_confirmation">Appointment Confirmation</option>
                <option value="appointment_reminder">Appointment Reminder</option>
                <option value="registration_update">Registration Update</option>
                <option value="queue_update">Queue Update</option>
                <option value="discharge_summary">Discharge Notification</option>
                <option value="follow_up_reminder">Follow-Up Reminder</option>
              </Select>
            </Field>
            <Field id="nt-msg" label="Message" required>
              <Input
                required
                value={notifMessage}
                onChange={(e) => setNotifMessage(e.target.value)}
                placeholder="Reminder: Bring prior lab slip"
              />
            </Field>
            <Button type="submit" variant="outline" disabled={!notifPatientId}>
              Create Notification
            </Button>
          </form>
        </SectionCard>
      </div>

      <SectionCard
        title="Follow-ups"
        description={`${fuRows.length} ${fuRows.length === 1 ? "follow-up" : "follow-ups"}`}
        action={
          <div className="w-40">
            <Select
              aria-label="Filter follow-ups by status"
              value={fuFilter}
              onChange={(e) => setFuFilter(e.target.value)}
            >
              <option value="">All statuses</option>
              <option value="scheduled">Scheduled</option>
              <option value="completed">Completed</option>
              <option value="missed">Missed</option>
              <option value="cancelled">Cancelled</option>
            </Select>
          </div>
        }
        flush
      >
        <div className="px-5 pb-5">
          {fuRows.length === 0 ? (
            <EmptyState
              icon={CalendarX2}
              title={fuFilter ? "No follow-ups with this status" : "No follow-ups yet"}
              description={
                fuFilter
                  ? "Choose another status to see other follow-ups."
                  : "Use the form above to schedule the first follow-up from a visit."
              }
              action={
                fuFilter ? (
                  <Button variant="outline" size="sm" onClick={() => setFuFilter("")}>
                    Show all
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <DataTable caption="Scheduled follow-ups">
              <thead>
                <tr>
                  <th scope="col">Patient</th>
                  <th scope="col">Date</th>
                  <th scope="col">Notes</th>
                  <th scope="col">Status</th>
                </tr>
              </thead>
              <tbody>
                {fuRows.map((f) => {
                  const who = nameOf(f.patient_id);
                  return (
                    <tr key={f.id}>
                      <td>
                        <div className="flex items-center gap-3">
                          <PersonAvatar name={who.name} size="sm" />
                          <span>
                            <span className="block font-medium text-ink">{who.name}</span>
                            {who.code && <span className="block text-caption text-ink-3">{who.code}</span>}
                          </span>
                        </div>
                      </td>
                      <td className="whitespace-nowrap">{formatDateOnly(f.scheduled_date)}</td>
                      <td className="text-ink-2">{f.notes || <span className="text-ink-3">No notes</span>}</td>
                      <td>
                        <StatusBadge status={f.status} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </DataTable>
          )}
        </div>
      </SectionCard>

      <SectionCard
        title="Notifications"
        description={`${notifRows.length} ${notifRows.length === 1 ? "notification" : "notifications"}`}
        action={
          <div className="flex flex-wrap items-center gap-2">
            <div className="w-40">
              <Select
                aria-label="Filter notifications by status"
                value={notifFilter}
                onChange={(e) => setNotifFilter(e.target.value)}
              >
                <option value="">All statuses</option>
                <option value="pending">Pending</option>
                <option value="sent">Sent</option>
                <option value="delivered">Delivered</option>
                <option value="failed">Failed</option>
                <option value="cancelled">Cancelled</option>
              </Select>
            </div>
            <Button
              size="sm"
              variant="outline"
              onClick={() => handleDispatchScheduled(false)}
              className="gap-1"
            >
              <Zap className="h-3.5 w-3.5" aria-hidden="true" /> Dispatch Due
            </Button>
            <Button size="sm" variant="secondary" onClick={() => handleDispatchScheduled(true)}>
              Send All Pending
            </Button>
          </div>
        }
        flush
      >
        <div className="px-5 pb-5">
          {notifRows.length === 0 ? (
            <EmptyState
              icon={BellOff}
              title={notifFilter ? "No notifications with this status" : "No notifications yet"}
              description={
                notifFilter
                  ? "Choose another status to see other notifications."
                  : "Notifications you create, and reminders from follow-ups, will be listed here."
              }
              action={
                notifFilter ? (
                  <Button variant="outline" size="sm" onClick={() => setNotifFilter("")}>
                    Show all
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <DataTable caption="Patient notifications">
              <thead>
                <tr>
                  <th scope="col">Patient</th>
                  <th scope="col">Message</th>
                  <th scope="col">Status</th>
                  <th scope="col">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {notifRows.map((n) => {
                  const who = nameOf(n.patient_id);
                  return (
                    <tr key={n.id}>
                      <td>
                        <div className="flex items-center gap-3">
                          <PersonAvatar name={who.name} size="sm" />
                          <span className="font-medium text-ink">{who.name}</span>
                        </div>
                      </td>
                      <td>
                        <span className="block text-ink">{n.message}</span>
                        <span className="block text-caption text-ink-3">{humanize(n.notification_type)}</span>
                      </td>
                      <td>
                        <StatusBadge status={n.delivery_status} />
                      </td>
                      <td className="text-right">
                        {n.delivery_status === "pending" && (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => handleMarkDelivered(n.id)}
                            aria-label={`Mark notification to ${who.name} as delivered`}
                          >
                            Mark Delivered
                          </Button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </DataTable>
          )}
        </div>
      </SectionCard>
    </div>
  );
}
