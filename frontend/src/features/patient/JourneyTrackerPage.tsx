import {
  CheckCircle2,
  Circle,
  PauseCircle,
  PlayCircle,
  PlusCircle,
  Route,
} from "lucide-react";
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
import type { JourneyHistoryEntry, JourneyStage } from "@/types/api";

const ORDERED_STAGES: Array<{ key: JourneyStage; label: string }> = [
  { key: "ENQUIRY", label: "1. Enquiry" },
  { key: "APPOINTMENT", label: "2. Appointment" },
  { key: "REGISTRATION", label: "3. Registration" },
  { key: "VISIT", label: "4. Visit" },
  { key: "DISCHARGE", label: "5. Discharge" },
  { key: "FOLLOW_UP", label: "6. Follow-Up" },
  { key: "COMPLETED", label: "7. Completed" },
];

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

  if (loading) return <LoadingState message="Loading journey tracker..." />;

  const latest = history[0] || null;
  const activeStageIndex = latest
    ? ORDERED_STAGES.findIndex((s) => s.key === latest.journey.current_stage)
    : -1;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Patient Journey Tracker</h1>
          <p className="text-xs text-muted-foreground">
            Backend-controlled 7-stage progress, interruption/resumption, and persistent audit log.
          </p>
        </div>
        <Button
          size="sm"
          disabled={busy}
          onClick={() =>
            runAction(() => api.journeys.create({ preferred_language: "en" }), "New journey started.")
          }
          className="gap-1.5"
        >
          <PlusCircle className="h-4 w-4" /> Start New Journey
        </Button>
      </div>

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      {!latest ? (
        <EmptyState
          title="No Patient Journeys Yet"
          description="Start your first hospital journey to track appointments, registration, visit, discharge, and follow-up."
          action={
            <Button
              onClick={() =>
                runAction(
                  () => api.journeys.create({ preferred_language: "en" }),
                  "New journey started."
                )
              }
            >
              Start My Journey
            </Button>
          }
        />
      ) : (
        <>
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex flex-wrap items-center justify-between gap-2 text-base">
                <span className="flex items-center gap-2">
                  <Route className="h-4 w-4 text-primary" /> Current Stage Progress
                </span>
                <div className="flex items-center gap-2">
                  <Badge
                    variant={
                      latest.journey.status === "interrupted"
                        ? "warning"
                        : latest.journey.status === "completed"
                          ? "success"
                          : "outline"
                    }
                  >
                    {latest.journey.status}
                  </Badge>
                  <Badge>{latest.journey.current_stage}</Badge>
                </div>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-2 sm:grid-cols-4 lg:grid-cols-7">
                {ORDERED_STAGES.map((st, idx) => {
                  const done =
                    latest.journey.current_stage === "COMPLETED" || activeStageIndex > idx;
                  const current =
                    latest.journey.current_stage !== "COMPLETED" && activeStageIndex === idx;
                  return (
                    <div
                      key={st.key}
                      className={`flex flex-col items-center rounded-md border p-2.5 text-center text-[11px] ${
                        current
                          ? "border-primary bg-primary/10 font-semibold text-primary"
                          : done
                            ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                            : "bg-slate-50 text-muted-foreground"
                      }`}
                    >
                      {done ? (
                        <CheckCircle2 className="mb-1 h-4 w-4 text-emerald-600" />
                      ) : (
                        <Circle className="mb-1 h-4 w-4" />
                      )}
                      <span>{st.label}</span>
                    </div>
                  );
                })}
              </div>

              {latest.journey.status === "interrupted" && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                  <div>
                    <div className="font-semibold">Journey Interrupted</div>
                    <div>{latest.journey.interruption_reason || "Paused by user or staff."}</div>
                  </div>
                  <Button
                    size="sm"
                    disabled={busy}
                    onClick={() =>
                      runAction(
                        () => api.journeys.resume(latest.journey.id),
                        "Journey resumed."
                      )
                    }
                    className="gap-1.5"
                  >
                    <PlayCircle className="h-4 w-4" /> Resume Journey
                  </Button>
                </div>
              )}

              {latest.journey.status === "active" && (
                <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-xs">
                  <div className="flex flex-1 items-center gap-2">
                    <Input
                      placeholder="Reason to pause/interrupt journey (min 3 chars)"
                      value={interruptReason}
                      onChange={(e) => setInterruptReason(e.target.value)}
                      className="h-8 max-w-sm"
                    />
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={busy || interruptReason.trim().length < 3}
                      onClick={() =>
                        runAction(async () => {
                          await api.journeys.interrupt(latest.journey.id, interruptReason.trim());
                          setInterruptReason("");
                        }, "Journey interrupted.")
                      }
                      className="gap-1"
                    >
                      <PauseCircle className="h-3.5 w-3.5" /> Interrupt
                    </Button>
                  </div>

                  {(latest.journey.current_stage === "DISCHARGE" ||
                    latest.journey.current_stage === "FOLLOW_UP") && (
                    <Button
                      size="sm"
                      disabled={busy}
                      onClick={() =>
                        runAction(
                          () => api.journeys.complete(latest.journey.id),
                          "Journey marked COMPLETED."
                        )
                      }
                      className="gap-1"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Complete Journey
                    </Button>
                  )}
                </div>
              )}
            </CardContent>
          </Card>

          <div className="space-y-4">
            {history.map((entry) => (
              <Card key={entry.journey.id}>
                <CardHeader className="pb-2">
                  <CardTitle className="flex flex-wrap items-center justify-between gap-2 text-sm">
                    <span>
                      Journey started {new Date(entry.journey.created_at).toLocaleString()}
                    </span>
                    <div className="flex items-center gap-2">
                      <Badge variant="outline">{entry.journey.status}</Badge>
                      <Badge>{entry.journey.current_stage}</Badge>
                    </div>
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-2 text-xs">
                  {entry.events.map((ev) => (
                    <div
                      key={ev.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded border bg-slate-50 px-3 py-2"
                    >
                      <div className="space-y-0.5">
                        <div>
                          <Badge variant="secondary" className="mr-2 text-[10px]">
                            {ev.event_type}
                          </Badge>
                          <span className="font-medium text-slate-900">
                            {ev.from_stage ? `${ev.from_stage} → ${ev.to_stage}` : ev.to_stage}
                          </span>
                          <span className="ml-2 text-muted-foreground">
                            ({ev.trigger_source}
                            {ev.actor_role ? ` · ${ev.actor_role}` : ""})
                          </span>
                        </div>
                        {ev.notes && <div className="text-slate-600">{ev.notes}</div>}
                      </div>
                      <span className="text-muted-foreground">
                        {new Date(ev.created_at).toLocaleString()}
                      </span>
                    </div>
                  ))}
                </CardContent>
              </Card>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
