import { Banknote, MessageCircleQuestion, Receipt } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { api } from "@/api/client";
import { EmptyState, ErrorAlert, ListSkeleton } from "@/components/common/FeedbackStates";
import { PageHeader } from "@/components/common/PageHeader";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { NewMessageDialog, type MessagePreset } from "@/features/patient/messages/NewMessageDialog";
import { inr } from "@/lib/care";
import { humanize } from "@/lib/format";
import { formatDateOnly, formatHospitalDate } from "@/lib/hospitalTime";
import { useLoad } from "@/lib/useLoad";

export function PatientBillingPage() {
  const navigate = useNavigate();
  const { data, loading, error } = useLoad(() => api.billing.mine(), [], "Could not load your bills.");
  const [ask, setAsk] = useState<MessagePreset | null>(null);
  const invoices = data ?? [];
  const totalDue = invoices
    .filter((i) => i.status === "unpaid" || i.status === "partially_paid")
    .reduce((sum, i) => sum + i.patient_due, 0);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Bills & payments"
        description="Your invoices, insurance cover and payments recorded by the billing desk."
        actions={
          <Button
            variant="outline"
            className="gap-2"
            onClick={() => setAsk({ team: "billing", kind: "billing_query", lockTeam: true, subject: "Question about my bill" })}
          >
            <MessageCircleQuestion className="h-4 w-4" aria-hidden="true" />
            Ask billing
          </Button>
        }
      />

      <SectionCard title="How to pay">
        <div className="flex gap-3 text-sm text-ink-2">
          <Banknote className="mt-0.5 h-5 w-5 shrink-0 text-brand-700" aria-hidden="true" />
          <p>
            You pay at the hospital billing counter by cash, card or UPI. There is no online payment. Quote the invoice date
            or patient code at the counter, and the billing desk records your payment here. Questions first? Use Ask billing.
          </p>
        </div>
      </SectionCard>

      <ErrorAlert message={error} />
      {loading && !data ? (
        <ListSkeleton rows={2} label="Loading bills" />
      ) : invoices.length === 0 && !error ? (
        <EmptyState icon={Receipt} title="No bills yet" description="Invoices from your visits will appear here." />
      ) : (
        <>
          {totalDue > 0 && (
            <p className="text-sm text-ink-2">
              Total due: <span className="text-heading tabular-nums text-ink">{inr(totalDue)}</span>
            </p>
          )}
          <div className="space-y-4">
            {invoices.map((inv) => (
              <SectionCard
                key={inv.id}
                title={`Invoice of ${formatHospitalDate(inv.created_at)}`}
                description={inv.due_date ? `Due ${formatDateOnly(inv.due_date)}` : "No due date"}
                action={<StatusBadge status={inv.status} />}
              >
                <ul className="divide-y divide-line text-sm">
                  {inv.items.map((i, idx) => (
                    <li key={idx} className="flex justify-between gap-4 py-2 first:pt-0">
                      <span className="text-ink">{i.description}</span>
                      <span className="tabular-nums text-ink">{inr(i.amount)}</span>
                    </li>
                  ))}
                </ul>
                <dl className="mt-3 space-y-1.5 border-t border-line pt-3 text-sm">
                  <div className="flex justify-between"><dt className="text-ink-3">Total</dt><dd className="tabular-nums">{inr(inv.total)}</dd></div>
                  <div className="flex justify-between"><dt className="text-ink-3">Insurance covered</dt><dd className="tabular-nums">{inr(inv.insurance_covered)}</dd></div>
                  <div className="flex justify-between font-semibold"><dt>Amount due</dt><dd className="tabular-nums">{inr(inv.patient_due)}</dd></div>
                </dl>
                {inv.payments.length > 0 && (
                  <div className="mt-4">
                    <h3 className="text-sm font-semibold text-ink">Payments</h3>
                    <ul className="mt-1 divide-y divide-line text-sm">
                      {inv.payments.map((p) => (
                        <li key={p.id} className="flex flex-wrap justify-between gap-x-4 py-1.5">
                          <span className="text-ink-2">
                            {formatHospitalDate(p.recorded_at)} · {humanize(p.method)}
                            {p.reference ? ` · ref ${p.reference}` : ""}
                          </span>
                          <span className="tabular-nums text-ink">{inr(p.amount)}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </SectionCard>
            ))}
          </div>
        </>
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
