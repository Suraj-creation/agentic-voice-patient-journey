import { AlertTriangle } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, api } from "@/api/client";
import { EmptyState, ErrorAlert, LoadingState } from "@/components/common/FeedbackStates";
import { Field } from "@/components/common/Field";
import { PageHeader } from "@/components/common/PageHeader";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { formatHospitalDate, formatHospitalDateTime } from "@/lib/hospitalTime";
import type { LocalizedDischargeRead, VisitRead } from "@/types/api";

interface VisitWithLocalizedDischarge {
  visit: VisitRead;
  discharge: LocalizedDischargeRead | null;
}

const LANGUAGES = [
  { code: "en", label: "English" },
  { code: "hi", label: "Hindi (हिन्दी)" },
  { code: "kn", label: "Kannada (ಕನ್ನಡ)" },
  { code: "bn", label: "Bengali (বাংলা)" },
];

export function DischargeInfoPage() {
  const [visits, setVisits] = useState<VisitRead[]>([]);
  const [items, setItems] = useState<VisitWithLocalizedDischarge[]>([]);
  const [language, setLanguage] = useState("en");
  const [loading, setLoading] = useState(true);
  const [switching, setSwitching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const request = useRef(0);

  const fetchAll = useCallback(async (list: VisitRead[], lang: string) => {
    const results = await Promise.all(
      list.map(async (visit) => {
        try {
          const discharge = await api.discharge.localized(visit.id, lang);
          return { visit, discharge };
        } catch {
          return { visit, discharge: null };
        }
      })
    );
    return results;
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const id = ++request.current;
    try {
      const profile = await api.patients.me().catch(() => null);
      const lang = profile?.preferred_language || "en";
      const list = await api.visits.list();
      const results = await fetchAll(list, lang);
      if (id !== request.current) return;
      setLanguage(lang);
      setVisits(list);
      setItems(results);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load discharge info.");
    } finally {
      setLoading(false);
    }
  }, [fetchAll]);

  useEffect(() => {
    load();
  }, [load]);

  const changeLanguage = async (lang: string) => {
    setLanguage(lang);
    setSwitching(true);
    const id = ++request.current;
    const results = await fetchAll(visits, lang);
    if (id !== request.current) return;
    setItems(results);
    setSwitching(false);
  };

  if (loading) return <LoadingState message="Loading discharge summaries..." />;

  const withDischarges = items.filter((x) => x.discharge !== null);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Discharge information"
        description="Your care instructions after each hospital visit, approved by your clinician."
        actions={
          <Field id="discharge-language" label="Language" className="w-48">
            <Select
              value={language}
              disabled={switching}
              onChange={(e) => changeLanguage(e.target.value)}
            >
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>
                  {l.label}
                </option>
              ))}
            </Select>
          </Field>
        }
      />

      {error && (
        <div className="space-y-2">
          <ErrorAlert message={error} />
          <Button size="sm" variant="outline" onClick={load}>
            Retry
          </Button>
        </div>
      )}

      {withDischarges.length === 0 ? (
        <EmptyState
          title="No discharge records yet"
          description="Approved discharge instructions will appear here once your hospital visit is completed."
        />
      ) : (
        <div className={switching ? "space-y-5 opacity-60" : "space-y-5"} aria-busy={switching}>
          {withDischarges.map(({ visit, discharge }) => {
            const d = discharge!;
            return (
              <SectionCard
                key={visit.id}
                title={`Visit on ${formatHospitalDate(visit.check_in_at)}`}
                description={d.discharged_at ? `Discharged ${formatHospitalDateTime(d.discharged_at)}` : undefined}
                action={
                  <div className="flex flex-wrap items-center justify-end gap-2">
                    <StatusBadge status={d.approval_status} />
                    <span className="text-sm text-ink-3">
                      {d.translation_approved
                        ? `Approved translation (${d.requested_language.toUpperCase()})`
                        : `Original text (${d.source_language.toUpperCase()})`}
                    </span>
                  </div>
                }
              >
                <div className="space-y-4">
                  {d.clinical_notice && (
                    <div className="flex items-start gap-2.5 rounded-lg border border-warning-line bg-warning-soft p-3.5 text-sm text-warning-ink">
                      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                      <span>{d.clinical_notice}</span>
                    </div>
                  )}
                  <div className="rounded-lg border border-line bg-surface-2 p-4 sm:p-5">
                    <h3 className="text-heading text-ink">
                      {d.is_clinically_approved
                        ? "Clinician-approved instructions"
                        : "Pending clinical approval (draft only)"}
                    </h3>
                    <p className="mt-2 max-w-prose whitespace-pre-wrap text-base leading-relaxed text-ink-2">
                      {d.instructions_text}
                    </p>
                  </div>
                </div>
              </SectionCard>
            );
          })}
        </div>
      )}
    </div>
  );
}
