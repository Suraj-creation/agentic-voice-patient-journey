import { useEffect, useState } from "react";

import { api } from "@/api/client";
import { StatGrid, StatTile } from "@/components/common/StatTile";
import { inr } from "@/lib/care";
import { formatHospitalDate } from "@/lib/hospitalTime";

interface Summary {
  unread: number | null;
  latestResult: string | null;
  resultCount: number | null;
  billsDue: number | null;
  billsDueAmount: number;
  rxReady: number | null;
}

/** Four links into the care-team pages. Each figure loads on its own; a failed one shows a dash. */
export function CareSummary() {
  const [s, setS] = useState<Summary>({
    unread: null,
    latestResult: null,
    resultCount: null,
    billsDue: null,
    billsDueAmount: 0,
    rxReady: null,
  });

  useEffect(() => {
    let live = true;
    const patch = (p: Partial<Summary>) => live && setS((prev) => ({ ...prev, ...p }));
    api.care.unread().then((u) => patch({ unread: new Set(u.map((m) => m.task_id)).size })).catch(() => undefined);
    api.lab
      .mine()
      .then((o) => patch({ resultCount: o.length, latestResult: o[0]?.released_at ?? null }))
      .catch(() => undefined);
    api.billing
      .mine()
      .then((inv) => {
        const due = inv.filter((i) => i.status === "unpaid" || i.status === "partially_paid");
        patch({ billsDue: due.length, billsDueAmount: due.reduce((t, i) => t + i.patient_due, 0) });
      })
      .catch(() => undefined);
    api.pharmacy
      .mine()
      .then((rx) => patch({ rxReady: rx.filter((r) => r.status === "ready").length }))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  return (
    <section aria-label="From your care team">
      <h2 className="mb-3 text-heading text-ink">From your care team</h2>
      <StatGrid>
        <StatTile
          label="Unread messages"
          value={s.unread ?? "-"}
          hint={s.unread ? "Conversations with new replies" : "You are up to date"}
          tone={s.unread ? "info" : "default"}
          to="/patient/messages"
        />
        <StatTile
          label="Test results"
          value={s.resultCount ?? "-"}
          hint={s.latestResult ? `Latest released ${formatHospitalDate(s.latestResult)}` : "Released results appear here"}
          to="/patient/results"
        />
        <StatTile
          label="Bills due"
          value={s.billsDue ?? "-"}
          hint={s.billsDue ? `${inr(s.billsDueAmount)} to pay at the counter` : "Nothing to pay"}
          tone={s.billsDue ? "warning" : "default"}
          to="/patient/billing"
        />
        <StatTile
          label="Prescriptions ready"
          value={s.rxReady ?? "-"}
          hint={s.rxReady ? "Ready to collect at the pharmacy" : "None ready yet"}
          tone={s.rxReady ? "success" : "default"}
          to="/patient/prescriptions"
        />
      </StatGrid>
    </section>
  );
}
