import { X } from "lucide-react";
import { useState } from "react";

import { controlClass } from "@/components/ui/input";
import { cn } from "@/lib/utils";

/** Free-text chips: type and press Enter (or comma) to add, Backspace on empty removes the last. */
export function ChipInput({
  id,
  value,
  onChange,
  placeholder,
  label,
}: {
  id: string;
  value: string[];
  onChange: (next: string[]) => void;
  placeholder?: string;
  label: string;
}) {
  const [draft, setDraft] = useState("");
  const add = (raw: string) => {
    const v = raw.trim();
    if (v && !value.some((x) => x.toLowerCase() === v.toLowerCase())) onChange([...value, v]);
    setDraft("");
  };
  return (
    <div>
      {value.length > 0 && (
        <ul className="mb-2 flex flex-wrap gap-1.5" aria-label={label}>
          {value.map((c) => (
            <li key={c} className="inline-flex items-center gap-1 rounded-full border border-brand-200 bg-brand-50 py-0.5 pl-2.5 pr-1 text-xs font-semibold text-brand-800">
              {c}
              <button type="button" aria-label={`Remove ${c}`} className="flex h-5 w-5 cursor-pointer items-center justify-center rounded-full hover:bg-brand-100" onClick={() => onChange(value.filter((x) => x !== c))}>
                <X className="h-3 w-3" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <input
        id={id}
        className={cn(controlClass)}
        value={draft}
        placeholder={placeholder ?? "Type and press Enter"}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={() => add(draft)}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === ",") {
            e.preventDefault();
            add(draft);
          } else if (e.key === "Backspace" && !draft && value.length) {
            onChange(value.slice(0, -1));
          }
        }}
      />
    </div>
  );
}

/** Fixed options as toggle chips (for example consultation modes). */
export function ToggleChips({
  options,
  value,
  onChange,
  label,
}: {
  options: Array<{ value: string; label: string }>;
  value: string[];
  onChange: (next: string[]) => void;
  label: string;
}) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-2">
      {options.map((o) => {
        const on = value.includes(o.value);
        return (
          <button
            key={o.value}
            type="button"
            aria-pressed={on}
            onClick={() => onChange(on ? value.filter((v) => v !== o.value) : [...value, o.value])}
            className={cn(
              "h-9 cursor-pointer rounded-full border px-3.5 text-[13px] font-semibold transition-colors",
              on ? "border-brand-700 bg-brand-700 text-white" : "border-line-strong bg-surface text-ink-2 hover:bg-brand-50"
            )}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}
