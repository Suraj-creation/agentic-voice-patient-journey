import { Button } from "@astryxdesign/core/Button";
import { Download } from "lucide-react";
import { useState } from "react";

import { api, type DocumentKind } from "@/api/client";
import { LabFlag } from "@/components/common/LabFlag";
import { StatusBadge } from "@/components/common/StatusBadge";
import { humanize } from "@/lib/format";
import type { AIMessageRead } from "@/types/api";

type Rec = Record<string, any>; // tool payloads are loosely typed JSON

function date(iso?: string | null): string {
  const d = iso ? new Date(iso) : null;
  return d && !Number.isNaN(d.getTime()) ? d.toLocaleDateString(undefined, { dateStyle: "medium" }) : "";
}

const inr = (n: number | undefined) => `INR ${(n ?? 0).toLocaleString("en-IN")}`;

function DownloadButton({ kind, id, label = "Download PDF" }: { kind: DocumentKind; id: string; label?: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.documents.download(kind, id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Download failed.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex flex-col items-start gap-1">
      <Button
        variant="secondary"
        size="sm"
        label={label}
        icon={<Download className="h-4 w-4" aria-hidden="true" />}
        isLoading={busy}
        onClick={() => void run()}
      />
      {error && (
        <p role="alert" className="text-xs text-danger">
          {error}
        </p>
      )}
    </div>
  );
}

function Card({ title, subtitle, status, children, footer }: {
  title: string;
  subtitle?: string;
  status?: string;
  children: React.ReactNode;
  footer: React.ReactNode;
}) {
  return (
    <div className="w-full max-w-[85%] rounded-xl border border-line bg-surface p-4 sm:max-w-[75%]">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-sm font-semibold text-ink">{title}</h3>
          {subtitle && <p className="text-xs text-ink-3">{subtitle}</p>}
        </div>
        {status && <StatusBadge status={status} />}
      </div>
      {children}
      {footer && <div className="mt-3">{footer}</div>}
    </div>
  );
}

function LabCard({ order, more }: { order: Rec; more: number }) {
  const results: Rec[] = order.results ?? [];
  const sub = [order.ordering_doctor_name, date(order.released_at) && `Released ${date(order.released_at)}`]
    .filter(Boolean)
    .join(" · ");
  return (
    <Card
      title={order.test_name}
      subtitle={sub}
      footer={
        <div className="flex flex-wrap items-center gap-3">
          {order.order_id && <DownloadButton kind="lab" id={order.order_id} />}
          {more > 0 && <span className="text-xs text-ink-3">+{more} more result set(s)</span>}
        </div>
      }
    >
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-ink-3">
            <tr>
              <th className="py-1 pr-3 font-medium">Test</th>
              <th className="py-1 pr-3 font-medium">Result</th>
              <th className="py-1 pr-3 font-medium">Range</th>
              <th className="py-1 font-medium">Flag</th>
            </tr>
          </thead>
          <tbody>
            {results.map((r, i) => (
              <tr key={i} className="border-t border-line">
                <td className="py-1.5 pr-3">{r.analyte}</td>
                <td className="py-1.5 pr-3 font-medium tabular-nums">
                  {r.value} {r.unit ?? ""}
                </td>
                <td className="py-1.5 pr-3 text-ink-3">{r.reference_range ?? "-"}</td>
                <td className="py-1.5">
                  <LabFlag flag={r.flag} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function RxCard({ rx, more }: { rx: Rec; more: number }) {
  const items: Rec[] = rx.items ?? [];
  return (
    <Card
      title="Prescription"
      subtitle={[rx.doctor_name, date(rx.issued_at)].filter(Boolean).join(" · ")}
      status={rx.status}
      footer={
        <div className="flex flex-wrap items-center gap-3">
          <DownloadButton kind="prescription" id={rx.prescription_id} />
          {more > 0 && <span className="text-xs text-ink-3">+{more} more prescription(s)</span>}
        </div>
      }
    >
      <ul className="space-y-1 text-sm">
        {items.map((it, i) => (
          <li key={i}>
            <span className="font-medium">{it.drug}</span>{" "}
            <span className="text-ink-3">
              {[it.strength, it.dose, it.frequency, it.duration].filter(Boolean).join(" · ")}
            </span>
          </li>
        ))}
      </ul>
      {rx.pharmacy_note && <p className="mt-2 text-xs text-ink-3">{rx.pharmacy_note}</p>}
    </Card>
  );
}

function InvoiceCard({ inv, more }: { inv: Rec; more: number }) {
  return (
    <Card
      title="Invoice"
      subtitle={[date(inv.created_at), inv.due_date && `Due ${date(inv.due_date)}`].filter(Boolean).join(" · ")}
      status={inv.status}
      footer={
        <div className="flex flex-wrap items-center gap-3">
          <DownloadButton kind="invoice" id={inv.invoice_id} />
          {more > 0 && <span className="text-xs text-ink-3">+{more} more invoice(s)</span>}
        </div>
      }
    >
      {inv.description && <p className="mb-2 text-sm text-ink-3">{inv.description}</p>}
      <dl className="grid grid-cols-3 gap-2 text-sm">
        {[
          ["Total", inv.total],
          ["Insurance", inv.insurance_covered],
          ["You pay", inv.patient_due],
        ].map(([k, v]) => (
          <div key={k as string}>
            <dt className="text-xs text-ink-3">{k}</dt>
            <dd className="font-semibold tabular-nums">{inr(v as number)}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-2 text-xs text-ink-3">Payable at the hospital billing counter. {humanize(inv.status)}.</p>
    </Card>
  );
}

function when(iso?: string | null): string {
  const d = iso ? new Date(iso) : null;
  return d && !Number.isNaN(d.getTime())
    ? d.toLocaleString(undefined, { dateStyle: "full", timeStyle: "short", timeZone: "Asia/Kolkata" })
    : "";
}

function AppointmentCard({ appts, title }: { appts: Rec[]; title: string }) {
  return (
    <Card title={title} footer={null}>
      <ul className="divide-y divide-line">
        {appts.map((a) => (
          <li key={a.appointment_id} className="flex flex-wrap items-center justify-between gap-3 py-2">
            <div className="min-w-0">
              <p className="text-sm font-medium text-ink">{a.doctor_name ?? "Your doctor"}</p>
              <p className="text-xs text-ink-3">{when(a.scheduled_at)}</p>
            </div>
            <div className="flex items-center gap-2">
              <StatusBadge status={a.status} />
              <DownloadButton kind="appointment" id={a.appointment_id} label="Download slip" />
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** Cards for released records the assistant just looked up, built from its successful tool results. */
export function RecordCards({ message }: { message: AIMessageRead }) {
  const ok = (message.tool_results_json ?? []).filter((t) => t.success) as Rec[];
  const find = (name: string, key: string): Rec[] | null => {
    const hit = ok.find((t) => (t.tool ?? t.name) === name);
    const list = hit?.result?.[key];
    return Array.isArray(list) && list.length > 0 ? list : null;
  };
  const labs = find("get_released_lab_results", "orders");
  const rxs = find("get_my_prescriptions", "prescriptions");
  const invs = find("get_my_invoices", "invoices");
  // A booking or a move just happened: one slip. A list: every upcoming visit.
  const changed = ["confirm_appointment_booking", "reschedule_appointment"]
    .map((n) => ok.find((t) => (t.tool ?? t.name) === n)?.result?.appointment)
    .find(Boolean) as Rec | undefined;
  const upcoming = (find("get_patient_appointments", "appointments") ?? []).filter((a) =>
    ["confirmed", "pending"].includes(a.status),
  );
  const shown = (n: number) => Math.min(n, 3);
  if (!labs && !rxs && !invs && !changed && upcoming.length === 0) return null;
  return (
    <>
      {changed && <AppointmentCard appts={[changed]} title="Appointment confirmed" />}
      {!changed && upcoming.length > 0 && (
        <AppointmentCard appts={upcoming.slice(0, 5)} title="Your upcoming appointments" />
      )}
      {labs?.slice(0, shown(labs.length)).map((o, i) => (
        <LabCard key={o.order_id ?? i} order={o} more={i === 0 ? labs.length - shown(labs.length) : 0} />
      ))}
      {rxs?.slice(0, shown(rxs.length)).map((r, i) => (
        <RxCard key={r.prescription_id ?? i} rx={r} more={i === 0 ? rxs.length - shown(rxs.length) : 0} />
      ))}
      {invs?.slice(0, shown(invs.length)).map((v, i) => (
        <InvoiceCard key={v.invoice_id ?? i} inv={v} more={i === 0 ? invs.length - shown(invs.length) : 0} />
      ))}
    </>
  );
}
