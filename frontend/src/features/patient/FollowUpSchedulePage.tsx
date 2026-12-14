import { Bell, CalendarCheck, Check } from "lucide-react";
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
import type { FollowUpRead, NotificationRead } from "@/types/api";

export function FollowUpSchedulePage() {
  const [followUps, setFollowUps] = useState<FollowUpRead[]>([]);
  const [notifications, setNotifications] = useState<NotificationRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [fu, notifs] = await Promise.all([api.followUps.list(), api.notifications.list()]);
      setFollowUps(fu);
      setNotifications(notifs);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load follow-up schedule.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const markCompleted = async (id: string) => {
    setBusyId(id);
    setError(null);
    setSuccess(null);
    try {
      await api.followUps.updateStatus(id, { status: "completed" });
      setSuccess("Follow-up marked as completed.");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not update follow-up.");
    } finally {
      setBusyId(null);
    }
  };

  const handleMarkNotificationRead = async (id: string) => {
    try {
      const updated = await api.notifications.markRead(id);
      setNotifications((prev) => prev.map((n) => (n.id === id ? updated : n)));
    } catch {
      // Non-critical UI state
    }
  };

  if (loading) return <LoadingState message="Loading follow-ups and reminders..." />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Follow-Up Schedule & Reminders</h1>
        <p className="text-xs text-muted-foreground">
          Review scheduled post-discharge follow-ups and notifications.
        </p>
      </div>

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <CalendarCheck className="h-4 w-4 text-primary" /> Scheduled Follow-Ups
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-xs">
          {followUps.length === 0 ? (
            <EmptyState
              title="No Follow-Ups Scheduled"
              description="Follow-up visits scheduled by your clinician will appear here."
            />
          ) : (
            followUps.map((fu) => (
              <div
                key={fu.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-md border p-3"
              >
                <div>
                  <div className="font-semibold text-slate-900">
                    Scheduled Date: {fu.scheduled_date}
                  </div>
                  {fu.notes && <div className="text-muted-foreground">{fu.notes}</div>}
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant={fu.status === "completed" ? "success" : "outline"}>
                    {fu.status}
                  </Badge>
                  {fu.status === "scheduled" && (
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={busyId === fu.id}
                      onClick={() => markCompleted(fu.id)}
                      className="gap-1"
                    >
                      <Check className="h-3.5 w-3.5" /> Mark Completed
                    </Button>
                  )}
                </div>
              </div>
            ))
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Bell className="h-4 w-4 text-primary" /> Notifications
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs">
          {notifications.length === 0 ? (
            <p className="text-muted-foreground">No notifications yet.</p>
          ) : (
            notifications.map((n) => (
              <div key={n.id} className="flex flex-wrap items-center justify-between gap-2 rounded border p-3">
                <div>
                  <div className="font-semibold text-slate-900">{n.message}</div>
                  <div className="text-muted-foreground">
                    {n.notification_type.replace(/_/g, " ")} ·{" "}
                    {new Date(n.scheduled_at).toLocaleString()}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant={n.delivery_status === "delivered" ? "success" : "warning"}>
                    {n.delivery_status}
                  </Badge>
                  {!n.is_read && n.delivery_status === "delivered" && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => handleMarkNotificationRead(n.id)}
                    >
                      Mark Read
                    </Button>
                  )}
                </div>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
