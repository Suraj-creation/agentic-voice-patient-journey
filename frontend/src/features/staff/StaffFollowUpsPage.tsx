import { Bell, CalendarCheck, Send, Zap } from "lucide-react";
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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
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
  const [scheduledDate, setScheduledDate] = useState(
    new Date(Date.now() + 14 * 86400 * 1000).toISOString().slice(0, 10)
  );
  const [notes, setNotes] = useState("");
  const [notifPatientId, setNotifPatientId] = useState("");
  const [notifType, setNotifType] = useState<NotificationType>("general");
  const [notifMessage, setNotifMessage] = useState("");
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
      setSuccess(`Simulated scheduler delivered ${res.dispatched_count} pending notification(s).`);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not dispatch notifications.");
    }
  };

  if (loading) return <LoadingState message="Loading follow-ups and notifications..." />;

  const patientMap = new Map(patients.map((p) => [p.id, p]));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Follow-Up & Reminder Management</h1>
        <p className="text-xs text-muted-foreground">
          Schedule post-visit follow-ups and manage patient notification delivery.
        </p>
      </div>

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <CalendarCheck className="h-4 w-4 text-primary" /> Schedule Follow-Up
            </CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleScheduleFollowUp} className="space-y-3">
              <div className="space-y-1">
                <Label htmlFor="fu-visit">Related Visit</Label>
                <select
                  id="fu-visit"
                  value={selectedVisitId}
                  onChange={(e) => setSelectedVisitId(e.target.value)}
                  className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                >
                  {visits.length === 0 ? (
                    <option value="">No visits recorded</option>
                  ) : (
                    visits.map((v) => {
                      const pt = patientMap.get(v.patient_id);
                      return (
                        <option key={v.id} value={v.id}>
                          {pt ? `${pt.first_name} ${pt.last_name}` : v.patient_id} ·{" "}
                          {new Date(v.check_in_at).toLocaleDateString()} ({v.status})
                        </option>
                      );
                    })
                  )}
                </select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="fu-date">Follow-Up Date</Label>
                <Input
                  id="fu-date"
                  type="date"
                  required
                  value={scheduledDate}
                  onChange={(e) => setScheduledDate(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="fu-notes">Instructions / Notes</Label>
                <Input
                  id="fu-notes"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Return for blood pressure review"
                />
              </div>
              <Button type="submit" disabled={!selectedVisitId}>
                Schedule Follow-Up
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <Send className="h-4 w-4 text-primary" /> Send Patient Notification
            </CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSendNotification} className="space-y-3">
              <div className="space-y-1">
                <Label htmlFor="nt-patient">Patient</Label>
                <select
                  id="nt-patient"
                  value={notifPatientId}
                  onChange={(e) => setNotifPatientId(e.target.value)}
                  className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                >
                  {patients.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.first_name} {p.last_name} ({p.patient_code})
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="nt-type">Notification Category</Label>
                <select
                  id="nt-type"
                  value={notifType}
                  onChange={(e) => setNotifType(e.target.value as NotificationType)}
                  className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                >
                  <option value="general">General</option>
                  <option value="appointment_confirmation">Appointment Confirmation</option>
                  <option value="appointment_reminder">Appointment Reminder</option>
                  <option value="registration_update">Registration Update</option>
                  <option value="queue_update">Queue Update</option>
                  <option value="discharge_summary">Discharge Notification</option>
                  <option value="follow_up_reminder">Follow-Up Reminder</option>
                </select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="nt-msg">Message</Label>
                <Input
                  id="nt-msg"
                  required
                  value={notifMessage}
                  onChange={(e) => setNotifMessage(e.target.value)}
                  placeholder="Reminder: Bring prior lab slip"
                />
              </div>
              <Button type="submit" variant="outline" disabled={!notifPatientId}>
                Create Notification
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">All Follow-Ups ({followUps.length})</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {followUps.length === 0 ? (
              <EmptyState
                title="No Follow-Ups"
                description="Scheduled follow-ups will appear here."
              />
            ) : (
              followUps.map((f) => {
                const pt = patientMap.get(f.patient_id);
                return (
                  <div key={f.id} className="flex items-center justify-between rounded border p-2.5">
                    <div>
                      <div className="font-semibold">
                        {pt ? `${pt.first_name} ${pt.last_name}` : f.patient_id} · {f.scheduled_date}
                      </div>
                      {f.notes && <div className="text-muted-foreground">{f.notes}</div>}
                    </div>
                    <Badge variant="outline">{f.status}</Badge>
                  </div>
                );
              })
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2 text-sm">
              <Bell className="h-4 w-4 text-primary" /> Notifications ({notifications.length})
            </CardTitle>
            <div className="flex flex-wrap gap-1.5">
              <Button
                size="sm"
                variant="outline"
                onClick={() => handleDispatchScheduled(false)}
                className="gap-1"
              >
                <Zap className="h-3.5 w-3.5" /> Dispatch Due
              </Button>
              <Button
                size="sm"
                variant="secondary"
                onClick={() => handleDispatchScheduled(true)}
              >
                Simulate All Pending
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {notifications.length === 0 ? (
              <p className="text-muted-foreground">No notifications created yet.</p>
            ) : (
              notifications.map((n) => {
                const pt = patientMap.get(n.patient_id);
                return (
                  <div key={n.id} className="flex flex-wrap items-center justify-between gap-2 rounded border p-2.5">
                    <div>
                      <div className="font-semibold">
                        {pt ? `${pt.first_name} ${pt.last_name}` : n.patient_id} ·{" "}
                        <span className="text-[11px] font-normal text-muted-foreground">
                          {n.notification_type.replace(/_/g, " ")}
                        </span>
                      </div>
                      <div className="text-muted-foreground">{n.message}</div>
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge variant={n.delivery_status === "delivered" ? "success" : "warning"}>
                        {n.delivery_status}
                      </Badge>
                      {n.delivery_status === "pending" && (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => handleMarkDelivered(n.id)}
                        >
                          Mark Delivered
                        </Button>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
