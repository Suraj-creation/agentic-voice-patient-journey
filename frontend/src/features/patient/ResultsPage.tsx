import { FlaskConical, MessageCircleQuestion } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { api } from "@/api/client";
import { DataTable } from "@/components/common/DataTable";
import { EmptyState, ErrorAlert, ListSkeleton } from "@/components/common/FeedbackStates";
import { ResultsTable } from "@/components/common/LabFlag";
import { PageHeader } from "@/components/common/PageHeader";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { NewMessageDialog, type MessagePreset } from "@/features/patient/messages/NewMessageDialog";
import { formatHospitalDate, formatHospitalDateTime } from "@/lib/hospitalTime";
import { useLoad } from "@/lib/useLoad";
import type { LabOrderPatientRead } from "@/types/api";

export function ResultsPage() {
  const navigate = useNavigate();
  const { data, loading, error, reload } = useLoad(() => api.lab.mine(), [], "Could not load your test results.");
  const [ask, setAsk] = useState<MessagePreset | null>(null);

  const askAbout = (o: LabOrderPatientRead) =>
    setAsk({
      team: "doctor",
      kind: "question",
      lockTeam: true,
      doctorName: o.ordering_doctor_name,
      subject: `Question about my ${o.test_name} results`,
      message: `I would like to ask about my ${o.test_name} results.`,
    });

  const orders = data ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Test results"
        description="Results appear here after your care team has reviewed and released them. Ranges and flags are shown as the lab reported them. Your doctor explains what they mean for you."
      />
      <ErrorAlert message={error} />
      {error && (
        <Button variant="outline" size="sm" onClick={() => void reload()}>
          Try again
        </Button>
      )}
      {loading && !data ? (
        <ListSkeleton rows={3} label="Loading test results" />
      ) : orders.length === 0 && !error ? (
        <EmptyState
          icon={FlaskConical}
          title="No released results yet"
          description="When your lab tests are ready and released by your care team, they will show up here."
        />
      ) : (
        orders.map((o) => (
          <SectionCard
            key={o.id}
            title={o.test_name}
            description={[
              o.ordering_doctor_name ? `Ordered by ${o.ordering_doctor_name}` : null,
              o.released_at ? `Released ${formatHospitalDate(o.released_at)}` : null,
            ]
              .filter(Boolean)
              .join(" · ")}
            action={<StatusBadge status={o.status} />}
            flush
          >
            {o.status !== "released" && (o.prep_instructions || o.scheduled_at) && (
              <div className="mx-5 mb-4 rounded-lg border border-info-line bg-info-soft px-3.5 py-3 text-sm text-info-ink">
                <div className="font-semibold">Before your test</div>
                {o.scheduled_at && <div>Scheduled: {formatHospitalDateTime(o.scheduled_at)}</div>}
                {o.prep_instructions && <p className="mt-1 whitespace-pre-wrap">{o.prep_instructions}</p>}
              </div>
            )}
            {o.results.length > 0 ? (
              <DataTable caption={`${o.test_name} results`} className="mx-5 mb-4">
                <ResultsTable results={o.results} />
              </DataTable>
            ) : (
              <p className="px-5 pb-4 text-sm text-ink-3">No results have been released for this test yet.</p>
            )}
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-5 py-3">
              <p className="text-caption text-ink-3">Not sure what a value means? Your doctor can explain it.</p>
              <Button variant="outline" size="sm" className="gap-1.5" onClick={() => askAbout(o)}>
                <MessageCircleQuestion className="h-4 w-4" aria-hidden="true" />
                Ask my doctor about these
              </Button>
            </div>
          </SectionCard>
        ))
      )}
      <NewMessageDialog
        open={ask !== null}
        onClose={() => setAsk(null)}
        preset={ask ?? undefined}
        onCreated={(t) => {
          setAsk(null);
          navigate(`/patient/messages?task=${t.id}`);
        }}
      />
    </div>
  );
}
