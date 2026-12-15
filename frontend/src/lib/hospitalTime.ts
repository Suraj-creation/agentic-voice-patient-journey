/** Appointments are real UTC instants; always display them in the hospital's timezone. */
export const HOSPITAL_TZ = "Asia/Kolkata";

/** Parse an API instant; an offset-less string (naive DB value) is UTC, not browser-local. */
export function parseInstant(iso: string): Date | null {
  const d = new Date(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso) || !iso.includes("T") ? iso : `${iso}Z`);
  return Number.isNaN(d.getTime()) ? null : d;
}

function fmt(iso: string, options: Intl.DateTimeFormatOptions): string {
  const d = parseInstant(iso);
  return d ? new Intl.DateTimeFormat("en-IN", { timeZone: HOSPITAL_TZ, ...options }).format(d) : iso;
}

/** "2:00 pm" */
export const formatHospitalTime = (iso: string) =>
  fmt(iso, { hour: "numeric", minute: "2-digit", hour12: true });

/** "Monday, 21 December 2026" */
export const formatHospitalDateLong = (iso: string) =>
  fmt(iso, { weekday: "long", day: "numeric", month: "long", year: "numeric" });

/** "Mon, 21 Dec 2026, 2:00 pm IST" */
export const formatHospitalDateTime = (iso: string) =>
  `${fmt(iso, {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  })} IST`;

/** "21 Dec 2026" */
export const formatHospitalDate = (iso: string) =>
  fmt(iso, { day: "numeric", month: "short", year: "numeric" });

/** "Mon, 21 Dec" */
export const formatHospitalDayShort = (iso: string) =>
  fmt(iso, { weekday: "short", day: "numeric", month: "short" });

/** "Mon, 21 Dec 2026, 2:00 pm" (no timezone suffix, for dense tables) */
export const formatHospitalDateTimeShort = (iso: string) =>
  fmt(iso, {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  });

/** Calendar date such as "2026-12-21" shown without any timezone shift: "21 Dec 2026". */
export function formatDateOnly(date: string): string {
  const d = new Date(`${date.slice(0, 10)}T00:00:00Z`);
  return Number.isNaN(d.getTime())
    ? date
    : new Intl.DateTimeFormat("en-IN", { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" }).format(d);
}

/** Today's calendar date in the hospital timezone as "YYYY-MM-DD" (for date inputs). */
export function hospitalToday(offsetDays = 0): string {
  const d = new Date(Date.now() + offsetDays * 86400000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: HOSPITAL_TZ }).format(d);
}

/** "Take care" style greeting by hospital-local hour. */
export function hospitalGreeting(now: Date = new Date()): string {
  const hour = Number(
    new Intl.DateTimeFormat("en-GB", { timeZone: HOSPITAL_TZ, hour: "numeric", hour12: false }).format(now)
  );
  return hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
}

/** Calendar date "2026-12-21" as short weekday + day: { weekday: "Mon", day: "21", month: "Dec" }. */
export function dateOnlyParts(date: string): { weekday: string; day: string; month: string } {
  const d = new Date(`${date.slice(0, 10)}T00:00:00Z`);
  const f = (o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-IN", { timeZone: "UTC", ...o }).format(d);
  return { weekday: f({ weekday: "short" }), day: f({ day: "numeric" }), month: f({ month: "short" }) };
}
