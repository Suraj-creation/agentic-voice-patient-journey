import { Badge } from "@/components/ui/badge";
import { humanize } from "@/lib/format";
import { cn } from "@/lib/utils";

type Tone = "success" | "warning" | "danger" | "info" | "brand" | "neutral";

/** Domain status -> semantic colour. One map for every status enum in the API. */
const STATUS_TONE: Record<string, Tone> = {
  // appointments
  pending: "warning",
  confirmed: "success",
  checked_in: "info",
  completed: "success",
  cancelled: "neutral",
  no_show: "danger",
  // registrations
  verified: "success",
  rejected: "danger",
  // journeys
  active: "brand",
  interrupted: "warning",
  on_hold: "warning",
  // visits
  waiting: "warning",
  in_consultation: "brand",
  discharged: "neutral",
  // queue
  called: "info",
  serving: "brand",
  skipped: "neutral",
  // discharge approval
  draft: "warning",
  approved: "success",
  // follow-ups
  scheduled: "info",
  missed: "danger",
  // notification delivery
  sent: "info",
  delivered: "success",
  failed: "danger",
  // care tasks
  open: "warning",
  in_progress: "brand",
  waiting_patient: "info",
  resolved: "success",
  declined: "neutral",
  escalated: "danger",
  // lab orders
  ordered: "warning",
  sample_collected: "info",
  resulted: "brand",
  released: "success",
  // prescriptions
  issued: "info",
  sent_to_pharmacy: "brand",
  ready: "success",
  dispensed: "neutral",
  // invoices
  unpaid: "warning",
  partially_paid: "info",
  paid: "success",
  waived: "neutral",
  // task priority
  routine: "neutral",
  soon: "warning",
  urgent: "danger",
};

const TONE_CLASS: Record<Tone, { badge: "success" | "warning" | "destructive" | "info" | "default" | "secondary"; dot: string }> = {
  success: { badge: "success", dot: "bg-success" },
  warning: { badge: "warning", dot: "bg-warning" },
  danger: { badge: "destructive", dot: "bg-danger" },
  info: { badge: "info", dot: "bg-info" },
  brand: { badge: "default", dot: "bg-brand-700" },
  neutral: { badge: "secondary", dot: "bg-ink-3" },
};

export function statusTone(status: string): Tone {
  return STATUS_TONE[status] ?? "neutral";
}

/** Pill with a status dot plus text, so colour is never the only signal. */
export function StatusBadge({
  status,
  label,
  className,
}: {
  status: string;
  label?: string;
  className?: string;
}) {
  const tone = TONE_CLASS[statusTone(status)];
  return (
    <Badge variant={tone.badge} className={cn("whitespace-nowrap", className)}>
      <span className={cn("h-1.5 w-1.5 rounded-full", tone.dot)} aria-hidden="true" />
      {label ?? humanize(status)}
    </Badge>
  );
}
