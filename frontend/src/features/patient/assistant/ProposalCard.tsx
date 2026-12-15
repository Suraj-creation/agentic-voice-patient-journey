import { Button } from "@astryxdesign/core/Button";
import { Text } from "@astryxdesign/core/Text";
import { Check, CircleSlash, Clock, CalendarCheck } from "lucide-react";

import { formatHospitalDateLong, formatHospitalTime, parseInstant } from "@/lib/hospitalTime";
import type { AIActionProposalRead } from "@/types/api";

const CONFIRM_LABEL: Record<string, string> = {
  BOOK_APPOINTMENT: "Confirm booking",
  RESCHEDULE_APPOINTMENT: "Confirm new time",
  CANCEL_APPOINTMENT: "Confirm cancellation",
  SUBMIT_REGISTRATION: "Submit registration",
  CHECK_IN_VISIT: "Check in",
  UPDATE_PATIENT_PROFILE: "Save changes",
};

const TITLE: Record<string, string> = {
  BOOK_APPOINTMENT: "Confirm your appointment",
  RESCHEDULE_APPOINTMENT: "Confirm the new time",
  CANCEL_APPOINTMENT: "Confirm cancellation",
  SUBMIT_REGISTRATION: "Confirm registration",
  CHECK_IN_VISIT: "Confirm check-in",
  UPDATE_PATIENT_PROFILE: "Confirm profile update",
};

function str(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value : null;
}

export function describeProposal(p: AIActionProposalRead) {
  const payload = p.payload_json ?? {};
  const doctor =
    str(payload.doctor_name) ??
    /\bwith (.+?) at \d{4}-/.exec(p.summary)?.[1]?.trim() ??
    /^(?:Book )?(.+?)(?: is available)? (?:at|on) \d{4}-/.exec(p.summary)?.[1]?.trim() ??
    null;
  const when =
    str(payload.scheduled_at) ??
    str(payload.new_scheduled_at) ??
    str(payload.scheduled_at_utc) ??
    /\bat (\d{4}-\d{2}-\d{2}T[^\s]+)/.exec(p.summary)?.[1] ??
    null;
  const valid = when !== null && parseInstant(when) !== null;
  return {
    doctor,
    date: when && valid ? formatHospitalDateLong(when) : null,
    time: when && valid ? `${formatHospitalTime(when)} IST` : null,
  };
}

const END_STATE: Record<string, { text: string; Icon: typeof Check; className: string }> = {
  executed: { text: "Confirmed", Icon: CalendarCheck, className: "text-emerald-800" },
  confirmed: { text: "Confirmed", Icon: CalendarCheck, className: "text-emerald-800" },
  rejected: { text: "Cancelled. Nothing was changed.", Icon: CircleSlash, className: "text-slate-700" },
  failed: { text: "This could not be completed.", Icon: CircleSlash, className: "text-red-800" },
  expired: { text: "This request expired. Ask again to continue.", Icon: Clock, className: "text-slate-700" },
};

export function ProposalCard({
  proposal,
  busy,
  onConfirm,
  onReject,
}: {
  proposal: AIActionProposalRead;
  busy: boolean;
  onConfirm: () => void;
  onReject: () => void;
}) {
  const { doctor, date, time } = describeProposal(proposal);
  const rows: Array<[string, string]> = [];
  if (doctor) rows.push(["Doctor", doctor]);
  if (date) rows.push(["Date", date]);
  if (time) rows.push(["Time", time]);
  const end = END_STATE[proposal.status];

  return (
    <section
      aria-label={TITLE[proposal.action_type] ?? "Confirm this request"}
      className="w-full max-w-[34rem] rounded-xl border border-slate-200 bg-white p-4"
    >
      <Text as="h3" type="label" weight="semibold">
        {TITLE[proposal.action_type] ?? "Confirm this request"}
      </Text>
      {rows.length > 0 ? (
        <dl className="mt-3 grid grid-cols-[5rem_1fr] gap-x-3 gap-y-1.5 text-sm">
          {rows.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-slate-500">{k}</dt>
              <dd className="font-medium text-slate-900">{v}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="mt-2 text-sm text-slate-800">{proposal.summary}</p>
      )}
      {proposal.status === "pending" ? (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button
            variant="primary"
            label={CONFIRM_LABEL[proposal.action_type] ?? "Confirm"}
            icon={<Check className="h-4 w-4" aria-hidden="true" />}
            isLoading={busy}
            onClick={onConfirm}
          />
          <Button variant="ghost" label="Cancel" isDisabled={busy} onClick={onReject} />
        </div>
      ) : (
        end && (
          <p className={`mt-3 flex items-center gap-1.5 text-sm font-medium ${end.className}`}>
            <end.Icon className="h-4 w-4" aria-hidden="true" />
            {end.text}
          </p>
        )
      )}
    </section>
  );
}
