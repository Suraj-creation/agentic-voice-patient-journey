import { AlertTriangle, FileText } from "lucide-react";
import { useEffect, useState } from "react";

import { ApiError, api } from "@/api/client";
import { EmptyState, ErrorAlert, LoadingState } from "@/components/common/FeedbackStates";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { LocalizedDischargeRead, VisitRead } from "@/types/api";

interface VisitWithLocalizedDischarge {
  visit: VisitRead;
  discharge: LocalizedDischargeRead | null;
}

export function DischargeInfoPage() {
  const [items, setItems] = useState<VisitWithLocalizedDischarge[]>([]);
  const [preferredLanguage, setPreferredLanguage] = useState("en");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const profile = await api.patients.me().catch(() => null);
        const lang = profile?.preferred_language || "en";
        setPreferredLanguage(lang);

        const visits = await api.visits.list();
        const results = await Promise.all(
          visits.map(async (visit) => {
            try {
              const discharge = await api.discharge.localized(visit.id, lang);
              return { visit, discharge };
            } catch {
              return { visit, discharge: null };
            }
          })
        );
        setItems(results);
      } catch (err) {
        setError(err instanceof ApiError ? err.detail : "Failed to load discharge info.");
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  if (loading) return <LoadingState message="Loading discharge summaries..." />;

  const withDischarges = items.filter((x) => x.discharge !== null);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Discharge Information</h1>
          <p className="text-xs text-muted-foreground">
            Clinician-approved post-visit discharge summaries and care instructions.
          </p>
        </div>
        <Badge variant="outline">Preferred Language: {preferredLanguage.toUpperCase()}</Badge>
      </div>

      <ErrorAlert message={error} />

      {withDischarges.length === 0 ? (
        <EmptyState
          title="No Discharge Records Yet"
          description="Approved discharge instructions will appear here once your hospital visit is completed."
        />
      ) : (
        <div className="space-y-4">
          {withDischarges.map(({ visit, discharge }) => (
            <Card key={visit.id}>
              <CardHeader className="pb-2">
                <CardTitle className="flex flex-wrap items-center justify-between gap-2 text-sm">
                  <span className="flex items-center gap-2">
                    <FileText className="h-4 w-4 text-primary" />
                    Visit {new Date(visit.check_in_at).toLocaleDateString()}
                  </span>
                  <div className="flex items-center gap-1.5">
                    <Badge
                      variant={
                        discharge!.approval_status === "approved"
                          ? "success"
                          : discharge!.approval_status === "rejected"
                            ? "destructive"
                            : "warning"
                      }
                    >
                      {discharge!.approval_status}
                    </Badge>
                    <Badge variant={discharge!.translation_approved ? "outline" : "warning"}>
                      {discharge!.translation_approved
                        ? `Approved (${discharge!.requested_language.toUpperCase()})`
                        : `Unapproved for ${discharge!.requested_language.toUpperCase()} — Verbatim ${discharge!.source_language.toUpperCase()}`}
                    </Badge>
                  </div>
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                {discharge!.clinical_notice && (
                  <div className="flex items-start gap-2 rounded-md border border-amber-300 bg-amber-50 p-2.5 text-amber-950">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
                    <span>{discharge!.clinical_notice}</span>
                  </div>
                )}
                <div className="rounded-md bg-slate-50 p-3">
                  <div className="font-semibold text-slate-900">
                    {discharge!.is_clinically_approved
                      ? "Clinician-Approved Instructions"
                      : "Pending Clinical Approval (Draft Only)"}
                  </div>
                  <p className="mt-1 whitespace-pre-wrap text-slate-700">
                    {discharge!.instructions_text}
                  </p>
                </div>
                {discharge!.discharged_at && (
                  <p className="text-muted-foreground">
                    Discharged: {new Date(discharge!.discharged_at).toLocaleString()}
                  </p>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
