import { ArrowRight, Check, PauseCircle, PlayCircle, PlusCircle } from "lucide-react";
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
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { formatHospitalDateTimeShort } from "@/lib/hospitalTime";
import { humanize } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { JourneyEventRead, JourneyHistoryEntry, JourneyStage } from "@/types/api";

const ORDERED_STAGES: Array<{ key: JourneyStage; label: string }> = [
  { key: "ENQUIRY", label: "Enquiry" },
  { key: "APPOINTMENT", label: "Appointment" },
  { key: "REGISTRATION", label: "Registration" },
  { key: "VISIT", label: "Visit" },
  { key: "DISCHARGE", label: "Discharge" },
  { key: "FOLLOW_UP", label: "Follow-up" },
  { key: "COMPLETED", label: "Completed" },
];

const stageLabel = (stage: JourneyStage | null | undefined) =>
  ORDERED_STAGES.find((s) => s.key === stage)?.label ?? humanize(stage);

function Stepper({ stage }: { stage: JourneyStage }) {
  const activeIndex = ORDERED_STAGES.findIndex((s) => s.key === stage);
  const finished = stage === "COMPLETED";
  return (
    <ol aria-label="Journey progress" className="flex flex-col sm:flex-row">
      {ORDERED_STAGES.map((st, idx) => {
        const done = finished || activeIndex > idx;
        const current = !finished && activeIndex === idx;
        const last = idx === ORDERED_STAGES.length - 1;
        return (
          <li
            key={st.key}
            aria-current={current ? "step" : undefined}
            className="relative flex gap-3 pb-6 last:pb-0 sm:flex-1 sm:flex-col sm:items-center sm:gap-2 sm:pb-0 sm:text-center"
          >
            {!last && (
              <span
                aria-hidden="true"
                className={cn(
                  "absolute left-[13px] top-7 h-[calc(100%-1.75rem)] w-0.5 sm:left-1/2 sm:top-[13px] sm:h-0.5 sm:w-full",
                  done ? "bg-brand-700" : "bg-line-strong"
                )}
              />
            )}
            <span
              aria-hidden="true"
              className={cn(
                "relative z-10 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border-2",
                done && "border-brand-700 bg-brand-700 text-white",
                current && "border-brand-700 bg-surface ring-4 ring-brand-100",
                !done && !current && "border-line-strong bg-surface"
              )}
            >
              {done && <Check className="h-4 w-4" />}
              {current && <span className="h-2.5 w-2.5 rounded-full bg-brand-700" />}
            </span>
            <span
              className={cn(
                "pt-0.5 text-sm sm:pt-0",
                current ? "font-bold text-ink" : done ? "font-medium text-ink-2" : "text-ink-3"
              )}
            >
              {st.label}
              <span className="sr-only">{done ? " (done)" : current ? " (current)" : " (upcoming)"}</span>
            </span>
          </li>
        );
      })}
    </ol>
  );
}

function eventWho(ev: JourneyEventRead): string {
  const source =
    ev.trigger_source === "patient_action"
      ? "You"
      : ev.trigger_source.startsWith("staff")
        ? "Hospital staff"
        : "Automatic update";
  return ev.actor_role && source !== "You" ? `${source} (${humanize(ev.actor_role)})` : source;
}

function Timeline({ events }: { events: JourneyEventRead[] }) {
  if (events.length === 0) return <p className="text-sm text-ink-3">No activity recorded yet.</p>;
  return (
    <ol>
      {events.map((ev, i) => (
        <li key={ev.id} className="relative flex gap-3 pb-5 last:pb-0">
          {i < events.length - 1 && (
            <span aria-hidden="true" className="absolute left-[5px] top-4 h-[calc(100%-0.5rem)] w-px bg-line-strong" />
          )}
          <span aria-hidden="true" className="relative z-10 mt-1.5 h-[11px] w-[11px] shrink-0 rounded-full border-2 border-brand-700 bg-surface" />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-baseline justify-between gap-x-4">
              <p className="text-sm font-semibold text-ink">{humanize(ev.event_type)}</p>
              <p className="text-sm text-ink-3">{formatHospitalDateTimeShort(ev.created_at)}</p>
            </div>
            <p className="flex flex-wrap items-center gap-1.5 text-sm text-ink-2">
              {ev.from_stage ? (
                <>
                  Stage: {stageLabel(ev.from_stage)}
                  <ArrowRight className="h-3.5 w-3.5 text-ink-3" aria-label="to" />
                  {stageLabel(ev.to_stage)}
                </>
              ) : (
                <>Stage: {stageLabel(ev.to_stage)}</>
              )}
            </p>
            {ev.notes && <p className="mt-0.5 text-sm text-ink-2">{ev.notes}</p>}
            <p className="text-sm text-ink-3">{eventWho(ev)}</p>
          </div>
        </li>
      ))}
    </ol>
  );
}

export function JourneyTrackerPage() {
  const [history, setHistory] = useState<JourneyHistoryEntry[]>([]);
  const [interruptReason, setInterruptReason] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadHistory = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const items = await api.journeys.history();
      setHistory(items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load journey history.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const runAction = async (fn: () => Promise<unknown>, okMsg: string) => {
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      await fn();
      setSuccess(okMsg);
      await loadHistory();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Journey action failed.");
    } finally {
      setBusy(false);
    }
  };

  const startJourney = () =>
    runAction(() => api.journeys.create({ preferred_language: "en" }), "New journey started.");

  if (loading) return <LoadingState message="Loading journey tracker..." />;

  const latest = history[0] || null;

  return (
    <div className="space-y-6">
      <PageHeader
        title="My journey"
        description="Follow where you are in your hospital visit and see everything that has happened so far."
        actions={
          <Button disabled={busy} onClick={startJourney}>
            <PlusCircle className="h-4 w-4" aria-hidden="true" /> Start New Journey
          </Button>
        }
      />

      {error && (
        <div className="space-y-2">
          <ErrorAlert message={error} />
          <Button size="sm" variant="outline" onClick={loadHistory}>
            Retry
          </Button>
        </div>
      )}
      <SuccessAlert message={success} />

      {!latest ? (
        <EmptyState
          title="No journeys yet"
          description="Start your first hospital journey to track your appointment, registration, visit, discharge and follow-up in one place."
          action={<Button onClick={startJourney}>Start My Journey</Button>}
        />
      ) : (
        <>
          <SectionCard
            title="Where you are now"
            description={`Current stage: ${stageLabel(latest.journey.current_stage)}`}
            action={<StatusBadge status={latest.journey.status} />}
          >
            <div className="space-y-5">
              <Stepper stage={latest.journey.current_stage} />

              {latest.journey.status === "interrupted" && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-warning-line bg-warning-soft p-4 text-warning-ink">
                  <div className="min-w-0">
                    <p className="text-sm font-semibold">Journey interrupted</p>
                    <p className="text-sm">
                      {latest.journey.interruption_reason || "Paused by you or hospital staff."}
                    </p>
                  </div>
                  <Button
                    disabled={busy}
                    onClick={() =>
                      runAction(() => api.journeys.resume(latest.journey.id), "Journey resumed.")
                    }
                  >
                    <PlayCircle className="h-4 w-4" aria-hidden="true" /> Resume Journey
                  </Button>
                </div>
              )}

              {latest.journey.status === "active" && (
                <div className="flex flex-wrap items-end justify-between gap-4 border-t border-line pt-4">
                  <div className="flex min-w-0 flex-1 flex-wrap items-end gap-2">
                    <Field
                      id="interrupt-reason"
                      label="Pause this journey"
                      hint="Tell us why (at least 3 characters)."
                      className="w-full max-w-sm"
                    >
                      <Input
                        placeholder="e.g. Travelling this week"
                        value={interruptReason}
                        onChange={(e) => setInterruptReason(e.target.value)}
                      />
                    </Field>
                    <Button
                      variant="outline"
                      disabled={busy || interruptReason.trim().length < 3}
                      onClick={() =>
                        runAction(async () => {
                          await api.journeys.interrupt(latest.journey.id, interruptReason.trim());
                          setInterruptReason("");
                        }, "Journey interrupted.")
                      }
                      className="mb-[22px]"
                    >
                      <PauseCircle className="h-4 w-4" aria-hidden="true" /> Interrupt
                    </Button>
                  </div>

                  {(latest.journey.current_stage === "DISCHARGE" ||
                    latest.journey.current_stage === "FOLLOW_UP") && (
                    <Button
                      disabled={busy}
                      onClick={() =>
                        runAction(
                          () => api.journeys.complete(latest.journey.id),
                          "Journey marked as completed."
                        )
                      }
                    >
                      <Check className="h-4 w-4" aria-hidden="true" /> Complete Journey
                    </Button>
                  )}
                </div>
              )}
            </div>
          </SectionCard>

          <section aria-labelledby="history-heading" className="space-y-3">
            <h2 id="history-heading" className="text-heading text-ink">
              Journey history
            </h2>
            {history.map((entry) => (
              <SectionCard
                key={entry.journey.id}
                title={`Journey started ${formatHospitalDateTimeShort(entry.journey.created_at)}`}
                description={`Stage: ${stageLabel(entry.journey.current_stage)}`}
                action={<StatusBadge status={entry.journey.status} />}
              >
                <Timeline events={entry.events} />
              </SectionCard>
            ))}
          </section>
        </>
      )}
    </div>
  );
}
