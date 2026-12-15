import { Collapsible } from "@astryxdesign/core/Collapsible";
import { Text } from "@astryxdesign/core/Text";
import { AlertCircle, Check, Clock } from "lucide-react";

import type { WorkflowEvent, WorkflowEventStatus } from "@/types/api";

const STATUS_ICON: Record<WorkflowEventStatus, { Icon: typeof Check; className: string; label: string }> = {
  done: { Icon: Check, className: "text-emerald-700", label: "Done" },
  waiting: { Icon: Clock, className: "text-amber-700", label: "Waiting" },
  failed: { Icon: AlertCircle, className: "text-red-700", label: "Failed" },
};

function summarize(events: WorkflowEvent[]): string {
  if (events.some((e) => e.status === "failed")) return "A step did not complete";
  if (events.some((e) => e.status === "waiting")) return "Waiting for you";
  return `${events.length} ${events.length === 1 ? "step" : "steps"} completed`;
}

export function WorkflowSteps({
  events,
  isOpen,
  onOpenChange,
}: {
  events: WorkflowEvent[];
  isOpen: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  if (events.length === 0) return null;
  return (
    <Collapsible
      isOpen={isOpen}
      onOpenChange={onOpenChange}
      chevronPosition="start"
      trigger={
        <Text type="supporting" size="sm">
          {summarize(events)}
        </Text>
      }
    >
      <ol className="mt-1 space-y-1.5 pb-1" aria-label="What the assistant did">
        {events.map((event, idx) => {
          const { Icon, className, label } = STATUS_ICON[event.status];
          return (
            <li key={`${event.type}-${idx}`} className="flex items-start gap-2 text-sm">
              <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${className}`} aria-hidden="true" />
              <span>
                <span className="sr-only">{label}: </span>
                {event.label}
              </span>
            </li>
          );
        })}
      </ol>
    </Collapsible>
  );
}
