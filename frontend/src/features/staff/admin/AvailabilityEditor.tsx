import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { api } from "@/api/client";
import { EmptyState, ErrorAlert, ListSkeleton, SuccessAlert } from "@/components/common/FeedbackStates";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { errorText, useLoad } from "@/lib/useLoad";
import type { AvailabilityWindow } from "@/types/api";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

const hhmm = (t: string) => t.slice(0, 5);

/** Client-side mirror of the server rules: end after start, no overlap on the same day. */
export function validateWindows(windows: AvailabilityWindow[]): string | null {
  for (const w of windows) {
    if (!w.start_time || !w.end_time) return "Every window needs a start and an end time.";
    if (hhmm(w.end_time) <= hhmm(w.start_time)) return `${DAYS[w.day_of_week]}: the end time must be after the start time.`;
    if (!Number.isInteger(w.slot_duration_minutes) || w.slot_duration_minutes < 5 || w.slot_duration_minutes > 240) {
      return `${DAYS[w.day_of_week]}: slot length must be between 5 and 240 minutes.`;
    }
  }
  const sorted = [...windows].sort((a, b) => a.day_of_week - b.day_of_week || hhmm(a.start_time).localeCompare(hhmm(b.start_time)));
  for (let i = 1; i < sorted.length; i++) {
    const prev = sorted[i - 1];
    const cur = sorted[i];
    if (prev.day_of_week === cur.day_of_week && hhmm(cur.start_time) < hhmm(prev.end_time)) {
      return `${DAYS[cur.day_of_week]}: ${hhmm(prev.start_time)}-${hhmm(prev.end_time)} overlaps ${hhmm(cur.start_time)}-${hhmm(cur.end_time)}.`;
    }
  }
  return null;
}

export function AvailabilityEditor({ doctorId }: { doctorId: string }) {
  const { data, loading, error: loadError } = useLoad(() => api.admin.doctors.availability(doctorId), [doctorId], "Could not load availability.");
  const [edited, setEdited] = useState<AvailabilityWindow[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const windows: AvailabilityWindow[] =
    edited ??
    (data ?? []).map((w) => ({
      day_of_week: w.day_of_week,
      start_time: hhmm(w.start_time),
      end_time: hhmm(w.end_time),
      slot_duration_minutes: w.slot_duration_minutes,
      is_available: w.is_available,
    }));

  const update = (next: AvailabilityWindow[]) => {
    setEdited(next);
    setSaved(false);
    setError(null);
  };
  const set = (i: number, patch: Partial<AvailabilityWindow>) => update(windows.map((w, idx) => (idx === i ? { ...w, ...patch } : w)));

  const save = async () => {
    const problem = validateWindows(windows);
    if (problem) return setError(problem);
    setBusy(true);
    setError(null);
    try {
      const rows = await api.admin.doctors.replaceAvailability(doctorId, windows);
      setEdited(
        rows.map((w) => ({ day_of_week: w.day_of_week, start_time: hhmm(w.start_time), end_time: hhmm(w.end_time), slot_duration_minutes: w.slot_duration_minutes, is_available: w.is_available }))
      );
      setSaved(true);
    } catch (e) {
      setError(errorText(e, "Could not save availability."));
    } finally {
      setBusy(false);
    }
  };

  if (loading && !data) return <ListSkeleton rows={3} label="Loading availability" />;

  return (
    <div className="space-y-3">
      <ErrorAlert message={loadError} />
      <p className="text-sm text-ink-3">Weekly windows patients can book into. Saving replaces the whole schedule.</p>
      {windows.length === 0 ? (
        <EmptyState title="No windows yet" description="Add a window so patients can book this doctor." className="py-6" />
      ) : (
        <ul className="space-y-2">
          {windows.map((w, i) => (
            <li key={i}>
              <fieldset className="grid grid-cols-2 gap-2 rounded-lg border border-line p-2.5 sm:grid-cols-[1.3fr_1fr_1fr_0.8fr_auto_auto]">
                <legend className="sr-only">Window {i + 1}</legend>
                <Select aria-label={`Day ${i + 1}`} value={w.day_of_week} onChange={(e) => set(i, { day_of_week: Number(e.target.value) })} className="col-span-2 sm:col-span-1">
                  {DAYS.map((d, idx) => (
                    <option key={d} value={idx}>
                      {d}
                    </option>
                  ))}
                </Select>
                <Input aria-label={`Start time ${i + 1}`} type="time" value={w.start_time} onChange={(e) => set(i, { start_time: e.target.value })} />
                <Input aria-label={`End time ${i + 1}`} type="time" value={w.end_time} onChange={(e) => set(i, { end_time: e.target.value })} />
                <div className="flex items-center gap-1.5">
                  <Input aria-label={`Slot minutes ${i + 1}`} type="number" min={5} max={240} value={w.slot_duration_minutes} onChange={(e) => set(i, { slot_duration_minutes: Number(e.target.value) })} />
                  <span className="text-caption text-ink-3">min slots</span>
                </div>
                <label className="flex items-center gap-1.5 text-sm text-ink-2">
                  <input type="checkbox" checked={w.is_available} onChange={(e) => set(i, { is_available: e.target.checked })} />
                  Open
                </label>
                <Button variant="ghost" size="icon" aria-label={`Remove window ${i + 1}`} onClick={() => update(windows.filter((_, idx) => idx !== i))}>
                  <Trash2 className="h-4 w-4" aria-hidden="true" />
                </Button>
              </fieldset>
            </li>
          ))}
        </ul>
      )}
      <ErrorAlert message={error} />
      {saved && <SuccessAlert message="Availability saved." />}
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" size="sm" className="gap-1.5" onClick={() => update([...windows, { day_of_week: 0, start_time: "09:00", end_time: "13:00", slot_duration_minutes: 30, is_available: true }])}>
          <Plus className="h-4 w-4" aria-hidden="true" />
          Add window
        </Button>
        <Button size="sm" onClick={() => void save()} disabled={busy}>
          Save availability
        </Button>
      </div>
    </div>
  );
}
