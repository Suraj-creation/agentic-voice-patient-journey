import { cn } from "@/lib/utils";

/** Hospital cross monogram in brand teal. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <span
      className={cn("flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-brand-700 text-white", className)}
      aria-hidden="true"
    >
      <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round">
        <path d="M12 5v14M5 12h14" />
      </svg>
    </span>
  );
}
