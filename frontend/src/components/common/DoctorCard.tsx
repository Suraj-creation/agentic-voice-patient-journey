import { Banknote, GraduationCap, Languages, MapPin } from "lucide-react";
import React from "react";

import { PersonAvatar } from "@/components/common/PersonAvatar";
import { cn } from "@/lib/utils";
import type { DepartmentRead, DoctorRead } from "@/types/api";

/** Doctor summary used by the directory and the booking flow. Optional fields render only when present. */
export function DoctorSummary({
  doctor,
  department,
  compact = false,
}: {
  doctor: DoctorRead;
  department?: DepartmentRead;
  compact?: boolean;
}) {
  const place = [department?.name, doctor.room ?? department?.floor_location].filter(Boolean).join(" · ");
  const languages = doctor.languages ?? [];
  const conditions = (doctor.conditions_treated ?? []).slice(0, compact ? 3 : 5);
  return (
    <div className="flex min-w-0 gap-3">
      <PersonAvatar name={doctor.full_name} size="lg" />
      <div className="min-w-0 flex-1 space-y-1.5">
        <div>
          <div className="truncate text-heading text-ink">{doctor.full_name}</div>
          <div className="truncate text-sm font-medium text-brand-800">{doctor.specialisation}</div>
        </div>
        {place && (
          <div className="flex items-center gap-1.5 text-sm text-ink-3">
            <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span className="truncate">{place}</span>
          </div>
        )}
        {(doctor.qualifications || doctor.years_experience) && (
          <div className="flex items-start gap-1.5 text-sm text-ink-3">
            <GraduationCap className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>
              {[doctor.qualifications, doctor.years_experience ? `${doctor.years_experience} years' experience` : null]
                .filter(Boolean)
                .join(" · ")}
            </span>
          </div>
        )}
        {!compact && doctor.bio && <p className="line-clamp-3 text-sm text-ink-2">{doctor.bio}</p>}
        {(languages.length > 0 || doctor.consultation_fee != null) && (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-ink-3">
            {languages.length > 0 && (
              <span className="inline-flex items-center gap-1.5">
                <Languages className="h-3.5 w-3.5" aria-hidden="true" /> {languages.join(", ")}
              </span>
            )}
            {doctor.consultation_fee != null && (
              <span className="inline-flex items-center gap-1.5">
                <Banknote className="h-3.5 w-3.5" aria-hidden="true" /> ₹{doctor.consultation_fee.toLocaleString("en-IN")}
              </span>
            )}
          </div>
        )}
        {conditions.length > 0 && (
          <ul className="flex flex-wrap gap-1.5 pt-0.5" aria-label="Conditions treated">
            {conditions.map((c) => (
              <li key={c} className="rounded-full bg-brand-50 px-2.5 py-0.5 text-xs font-medium text-brand-800">
                {c}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

export function DoctorCard({
  doctor,
  department,
  children,
  className,
}: {
  doctor: DoctorRead;
  department?: DepartmentRead;
  children?: React.ReactNode;
  className?: string;
}) {
  return (
    <article className={cn("flex flex-col justify-between gap-4 rounded-xl border border-line bg-surface p-5", className)}>
      <DoctorSummary doctor={doctor} department={department} />
      {children && <div className="flex flex-wrap gap-2">{children}</div>}
    </article>
  );
}
