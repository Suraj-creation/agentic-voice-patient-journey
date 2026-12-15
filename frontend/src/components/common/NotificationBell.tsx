import { Popover } from "@astryxdesign/core/Popover";
import { Bell, CheckCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import { StatusBadge } from "@/components/common/StatusBadge";
import { formatHospitalDateTimeShort } from "@/lib/hospitalTime";
import { humanize } from "@/lib/format";
import type { NotificationRead } from "@/types/api";

const POLL_MS = 60_000;

/** In-app notifications for the signed-in patient: unread count, recent list, mark read. */
export function NotificationBell() {
  const [items, setItems] = useState<NotificationRead[]>([]);
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState(false);

  const load = useCallback(async () => {
    try {
      const list = await api.notifications.list();
      setItems(list.filter((n) => n.delivery_status === "delivered"));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), POLL_MS);
    return () => clearInterval(timer);
  }, [load]);

  const unread = items.filter((n) => !n.is_read);

  const markRead = async (id: string) => {
    try {
      const updated = await api.notifications.markRead(id);
      setItems((prev) => prev.map((n) => (n.id === id ? updated : n)));
    } catch {
      // Leave the item unread; the next poll reconciles.
    }
  };

  const markAll = async () => {
    await Promise.all(unread.map((n) => markRead(n.id)));
  };

  const content = (
    <div className="w-[min(22rem,calc(100vw-2rem))]">
      <div className="flex items-center justify-between border-b border-line px-4 py-3">
        <h2 className="text-sm font-semibold text-ink">Notifications</h2>
        {unread.length > 0 && (
          <button
            type="button"
            onClick={() => void markAll()}
            className="inline-flex cursor-pointer items-center gap-1 text-xs font-semibold text-brand-700 hover:underline"
          >
            <CheckCheck className="h-3.5 w-3.5" aria-hidden="true" /> Mark all read
          </button>
        )}
      </div>
      <ul className="max-h-80 divide-y divide-line overflow-y-auto">
        {failed && items.length === 0 ? (
          <li className="px-4 py-6 text-center text-sm text-ink-3">Could not load notifications.</li>
        ) : items.length === 0 ? (
          <li className="px-4 py-6 text-center text-sm text-ink-3">You are all caught up.</li>
        ) : (
          items.slice(0, 8).map((n) => (
            <li key={n.id} className={n.is_read ? "px-4 py-3" : "bg-brand-50 px-4 py-3"}>
              <p className="text-sm text-ink">{n.message}</p>
              <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2">
                <span className="text-caption text-ink-3">
                  {humanize(n.notification_type)} · {formatHospitalDateTimeShort(n.scheduled_at)}
                </span>
                {n.is_read ? (
                  <StatusBadge status="completed" label="Read" />
                ) : (
                  <button
                    type="button"
                    onClick={() => void markRead(n.id)}
                    className="cursor-pointer text-xs font-semibold text-brand-700 hover:underline"
                  >
                    Mark read
                  </button>
                )}
              </div>
            </li>
          ))
        )}
      </ul>
    </div>
  );

  return (
    <Popover
      content={content}
      isOpen={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) void load();
      }}
      placement="below"
      alignment="end"
      padding={0}
      label="Notifications"
    >
      {(triggerProps) => (
        <button
          {...triggerProps}
          type="button"
          aria-label={unread.length > 0 ? `Notifications, ${unread.length} unread` : "Notifications"}
          className="relative inline-flex h-10 w-10 cursor-pointer items-center justify-center rounded-full text-ink-2 transition-colors hover:bg-brand-50 hover:text-brand-800"
        >
          <Bell className="h-5 w-5" aria-hidden="true" />
          {unread.length > 0 && (
            <span className="absolute right-1 top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-warm-700 px-1 text-[10px] font-bold leading-none text-white">
              {unread.length > 9 ? "9+" : unread.length}
            </span>
          )}
        </button>
      )}
    </Popover>
  );
}
