import { Banknote, FlaskConical, Pill, Stethoscope, HeartPulse, Building2, type LucideIcon } from "lucide-react";

import { parseInstant } from "@/lib/hospitalTime";
import type { CareQueue, CareTaskKind } from "@/types/api";

export const QUEUE_LABEL: Record<CareQueue, string> = {
  doctor: "Doctor",
  nursing: "Nursing",
  pharmacy: "Pharmacy",
  lab: "Lab",
  billing: "Billing",
  front_desk: "Front desk",
};

export const QUEUE_ICON: Record<CareQueue, LucideIcon> = {
  doctor: Stethoscope,
  nursing: HeartPulse,
  pharmacy: Pill,
  lab: FlaskConical,
  billing: Banknote,
  front_desk: Building2,
};

export const QUEUES: CareQueue[] = ["doctor", "nursing", "pharmacy", "lab", "billing", "front_desk"];

export const KIND_LABEL: Record<CareTaskKind, string> = {
  question: "Question",
  consult: "Consultation",
  callback: "Callback",
  refill: "Refill",
  report_request: "Report request",
  billing_query: "Billing query",
  outbound: "Message from team",
};

/** Queues each staff role works (mirrors the backend; admin sees all). */
export const ROLE_QUEUES: Record<string, CareQueue[]> = {
  doctor: ["doctor"],
  nurse: ["nursing"],
  pharmacist: ["pharmacy"],
  lab_technician: ["lab"],
  billing: ["billing"],
  receptionist: ["front_desk"],
  admin: QUEUES,
};

export const CONSULT_MODE_LABEL: Record<string, string> = {
  video: "Video",
  phone: "Phone",
  in_person: "In person",
};

/** "5 min", "3 h", "2 d" since an instant. */
export function ageOf(iso: string, now: number = Date.now()): string {
  const d = parseInstant(iso);
  if (!d) return "";
  const mins = Math.max(0, Math.round((now - d.getTime()) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min`;
  const hours = Math.round(mins / 60);
  if (hours < 48) return `${hours} h`;
  return `${Math.round(hours / 24)} d`;
}

/** INR with Indian digit grouping: 12,500. */
export function inr(amount: number | null | undefined): string {
  if (amount === null || amount === undefined) return "-";
  return `Rs ${new Intl.NumberFormat("en-IN").format(amount)}`;
}

/** datetime-local value (hospital wall clock) -> ISO instant. IST is a fixed +05:30 offset. */
export function localToIso(value: string): string | null {
  if (!value) return null;
  const d = new Date(`${value}:00+05:30`);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}

export function isHttpUrl(value: string): boolean {
  try {
    const u = new URL(value);
    return u.protocol === "https:" || u.protocol === "http:";
  } catch {
    return false;
  }
}
