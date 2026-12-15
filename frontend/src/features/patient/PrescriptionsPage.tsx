import { Pill, RefreshCw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "@/api/client";
import { EmptyState, ErrorAlert, ListSkeleton, SuccessAlert } from "@/components/common/FeedbackStates";
import { ConfirmDialog } from "@/components/common/Modal";
import { PageHeader } from "@/components/common/PageHeader";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { inr } from "@/lib/care";
import { formatHospitalDate } from "@/lib/hospitalTime";
import { errorText, useLoad } from "@/lib/useLoad";
import type { CareTaskPatientRead, PrescriptionPatientRead } from "@/types/api";

export function itemLine(i: PrescriptionPatientRead["items"][number]): string {
  return [i.strength, i.form, i.dose, i.frequency, i.duration && `for ${i.duration}`, i.quantity && `qty ${i.quantity}`]
    .filter(Boolean)
    .join(" · ");
}

export function PrescriptionsPage() {
  const { data, loading, error, reload } = useLoad(() => api.pharmacy.mine(), [], "Could not load your prescriptions.");
  const [target, setTarget] = useState<PrescriptionPatientRead | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [done, setDone] = useState<CareTaskPatientRead | null>(null);

  const confirm = async () => {
    if (!target) return;
    setBusy(true);
    setActionError(null);
    try {
      setDone(await api.pharmacy.requestRefill(target.id));
      setTarget(null);
      void reload();
    } catch (err) {
      setActionError(errorText(err, "Could not request the refill."));
    } finally {
      setBusy(false);
    }
  };

  const list = data ?? [];

  return (
    <div className="space-y-6">
      <PageHeader title="Prescriptions" description="Medicines your doctors have prescribed, with the pharmacy's status and quote." />
      <ErrorAlert message={error} />
      {done && (
        <SuccessAlert
          message="Refill requested. The pharmacy will reply in your messages."
        />
      )}
      {done && (
        <Link to={`/patient/messages?task=${done.id}`} className="text-sm text-brand-800 underline">
          Open the refill conversation
        </Link>
      )}
      {loading && !data ? (
        <ListSkeleton rows={3} label="Loading prescriptions" />
      ) : list.length === 0 && !error ? (
        <EmptyState icon={Pill} title="No prescriptions yet" description="Prescriptions from your doctors will appear here." />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {list.map((rx) => (
            <SectionCard
              key={rx.id}
              title={`Issued ${formatHospitalDate(rx.issued_at)}`}
              description={rx.doctor_name ? `Prescribed by ${rx.doctor_name}` : undefined}
              action={<StatusBadge status={rx.status} />}
            >
              <ul className="divide-y divide-line">
                {rx.items.map((i, idx) => (
                  <li key={`${i.drug}-${idx}`} className="py-2.5 first:pt-0">
                    <div className="text-sm font-semibold text-ink">{i.drug}</div>
                    <div className="text-caption text-ink-3">{itemLine(i) || "No further details"}</div>
                  </li>
                ))}
              </ul>
              <dl className="mt-3 space-y-1.5 border-t border-line pt-3 text-sm">
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-3">Pharmacy quote</dt>
                  <dd className="font-semibold tabular-nums text-ink">{rx.quote_total !== null ? inr(rx.quote_total) : "Not quoted yet"}</dd>
                </div>
                {rx.pharmacy_note && (
                  <div>
                    <dt className="text-ink-3">Note from pharmacy</dt>
                    <dd className="mt-0.5 text-ink">{rx.pharmacy_note}</dd>
                  </div>
                )}
              </dl>
              {rx.status !== "cancelled" && (
                <div className="mt-4">
                  <Button variant="outline" size="sm" className="gap-1.5" onClick={() => { setActionError(null); setTarget(rx); }}>
                    <RefreshCw className="h-4 w-4" aria-hidden="true" />
                    Request refill
                  </Button>
                </div>
              )}
            </SectionCard>
          ))}
        </div>
      )}
      <ConfirmDialog
        open={target !== null}
        title="Request a refill?"
        description="This sends a refill request to the pharmacy for the medicines below. They will confirm in your messages."
        confirmLabel="Request refill"
        cancelLabel="Not now"
        busy={busy}
        error={actionError}
        onConfirm={() => void confirm()}
        onClose={() => setTarget(null)}
      >
        <ul className="list-disc space-y-0.5 pl-5 text-sm text-ink-2">
          {target?.items.map((i, idx) => (
            <li key={idx}>{i.drug}</li>
          ))}
        </ul>
      </ConfirmDialog>
    </div>
  );
}
