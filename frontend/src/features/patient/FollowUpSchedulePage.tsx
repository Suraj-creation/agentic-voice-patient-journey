import { Check } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { ApiError, api } from "@/api/client";
import {
  EmptyState,
  ErrorAlert,
  LoadingState,
  SuccessAlert,
} from "@/components/common/FeedbackStates";
import { PageHeader } from "@/components/common/PageHeader";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { humanize } from "@/lib/format";
import { formatDateOnly, formatHospitalDateTimeShort, hospitalToday } from "@/lib/hospitalTime";
import { cn } from "@/lib/utils";
import type { FollowUpRead, NotificationRead } from "@/types/api";

const dayNumber = (date: string) => Date.parse(`${date.slice(0, 10)}T00:00:00Z`) / 86400000;

function relativeDay(date: string): string {
  const diff = Math.round(dayNumber(date) - dayNumber(hospitalToday()));
  if (diff === 0) return "Today";
  if (diff === 1) return "Tomorrow";
  if (diff === -1) return "Yesterday";
  return diff > 0 ? `In ${diff} days` : `${-diff} days ago`;
}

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

  const today = hospitalToday();
  const upcoming = followUps
    .filter((f) => f.status === "scheduled" && f.scheduled_date.slice(0, 10) >= today)
    .sort((a, b) => a.scheduled_date.localeCompare(b.scheduled_date));
  const earlier = followUps
    .filter((f) => !upcoming.includes(f))
    .sort((a, b) => b.scheduled_date.localeCompare(a.scheduled_date));

  const renderFollowUp = (fu: FollowUpRead, isUpcoming: boolean) => (
    <li key={fu.id} className="flex flex-wrap items-start justify-between gap-3 px-5 py-4">
      <div className="min-w-0">
        <p className={cn("text-heading", isUpcoming ? "text-ink" : "text-ink-2")}>
          {formatDateOnly(fu.scheduled_date)}
        </p>
        <p className="text-sm text-ink-3">{relativeDay(fu.scheduled_date)}</p>
        {fu.notes && <p className="mt-1.5 max-w-prose text-sm text-ink-2">{fu.notes}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={fu.status} />
        {fu.status === "scheduled" && (
          <Button
            size="sm"
            variant="outline"
            disabled={busyId === fu.id}
            onClick={() => markCompleted(fu.id)}
          >
            <Check className="h-4 w-4" aria-hidden="true" /> Mark Completed
          </Button>
        )}
      </div>
    </li>
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Follow-ups & reminders"
        description="Your scheduled follow-up visits after discharge, and the reminders we have sent you."
      />

      {error && (
        <div className="space-y-2">
          <ErrorAlert message={error} />
          <Button size="sm" variant="outline" onClick={loadData}>
            Retry
          </Button>
        </div>
      )}
      <SuccessAlert message={success} />

      {followUps.length === 0 ? (
        <EmptyState
          title="No follow-ups scheduled"
          description="Follow-up visits scheduled by your clinician will appear here."
        />
      ) : (
        <>
          <SectionCard title="Upcoming" description="Visits still ahead of you." flush>
            {upcoming.length === 0 ? (
              <p className="px-5 pb-5 text-sm text-ink-3">You have no upcoming follow-ups.</p>
            ) : (
              <ul className="divide-y divide-line border-t border-line">
                {upcoming.map((fu) => renderFollowUp(fu, true))}
              </ul>
            )}
          </SectionCard>

          {earlier.length > 0 && (
            <SectionCard title="Earlier" description="Completed, missed or past-due follow-ups." flush>
              <ul className="divide-y divide-line border-t border-line">
                {earlier.map((fu) => renderFollowUp(fu, false))}
              </ul>
            </SectionCard>
          )}
        </>
      )}

      <SectionCard title="Notifications" flush>
        {notifications.length === 0 ? (
          <p className="px-5 pb-5 text-sm text-ink-3">No notifications yet.</p>
        ) : (
          <ul className="divide-y divide-line border-t border-line">
            {notifications.map((n) => (
              <li key={n.id} className="flex flex-wrap items-start justify-between gap-3 px-5 py-3.5">
                <div className="flex min-w-0 gap-2.5">
                  {!n.is_read && (
                    <span className="mt-2 h-2 w-2 shrink-0 rounded-full bg-brand-700" aria-hidden="true" />
                  )}
                  <div className="min-w-0">
                    <p className={cn("text-sm text-ink", !n.is_read && "font-semibold")}>
                      {!n.is_read && <span className="sr-only">Unread: </span>}
                      {n.message}
                    </p>
                    <p className="text-sm text-ink-3">
                      {humanize(n.notification_type)} · {formatHospitalDateTimeShort(n.scheduled_at)}
                    </p>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge status={n.delivery_status} />
                  {!n.is_read && n.delivery_status === "delivered" && (
                    <Button size="sm" variant="outline" onClick={() => handleMarkNotificationRead(n.id)}>
                      Mark Read
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </SectionCard>
    </div>
  );
}
