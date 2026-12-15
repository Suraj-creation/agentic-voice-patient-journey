import { initialsOf } from "@/lib/format";
import { cn } from "@/lib/utils";

/** Pale tints chosen to keep AA contrast with the dark text beside them. */
const TINTS = [
  "bg-brand-100 text-brand-900",
  "bg-info-soft text-info-ink ring-1 ring-info-line",
  "bg-warm-100 text-warm-700",
  "bg-[#ede9fe] text-[#5b21b6]",
  "bg-[#fce7f3] text-[#9d174d]",
  "bg-success-soft text-success-ink ring-1 ring-success-line",
];

function hash(s: string): number {
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return h;
}

/** Stable initials in a pale tint of their own: identity, not data. */
export function PersonAvatar({
  name,
  size = "md",
  className,
}: {
  name: string;
  size?: "sm" | "md" | "lg";
  className?: string;
}) {
  const dim = size === "sm" ? "h-8 w-8 text-xs" : size === "lg" ? "h-14 w-14 text-lg" : "h-10 w-10 text-sm";
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-flex shrink-0 items-center justify-center rounded-full font-semibold",
        dim,
        TINTS[hash(name) % TINTS.length],
        className
      )}
    >
      {initialsOf(name)}
    </span>
  );
}
