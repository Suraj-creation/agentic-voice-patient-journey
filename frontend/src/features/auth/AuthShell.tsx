import { ArrowLeft, CalendarCheck, ShieldCheck, Ticket } from "lucide-react";
import React from "react";
import { Link } from "react-router-dom";

import { BrandMark } from "@/components/common/BrandMark";

const POINTS = [
  { icon: CalendarCheck, text: "Book and manage appointments in a few taps" },
  { icon: Ticket, text: "Follow your place in the queue as it moves" },
  { icon: ShieldCheck, text: "Your records are visible only to you and your care team" },
];

/** Split layout shared by the patient and staff sign-in pages. */
export function AuthShell({
  title,
  subtitle,
  crossLink,
  children,
}: {
  title: string;
  subtitle: string;
  crossLink: { to: string; label: string };
  children: React.ReactNode;
}) {
  return (
    <div className="grid min-h-screen bg-canvas lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <aside className="relative hidden flex-col justify-between overflow-hidden bg-brand-800 p-10 text-white lg:flex">
        <Link to="/" className="flex items-center gap-3" aria-label="Purposive Multispeciality Hospital home">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-white text-brand-800" aria-hidden="true">
            <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round">
              <path d="M12 5v14M5 12h14" />
            </svg>
          </span>
          <span className="text-lg font-semibold">Purposive Multispeciality Hospital</span>
        </Link>
        <div className="max-w-md space-y-8">
          <h2 className="text-3xl font-semibold leading-tight tracking-tight text-white">
            Care that keeps you informed, from the first call to your follow-up.
          </h2>
          <ul className="space-y-4">
            {POINTS.map(({ icon: Icon, text }) => (
              <li key={text} className="flex items-start gap-3 text-[15px] text-brand-50">
                <Icon className="mt-0.5 h-5 w-5 shrink-0 text-brand-200" aria-hidden="true" />
                {text}
              </li>
            ))}
          </ul>
        </div>
        <p className="text-sm text-brand-200">Purposive Multispeciality Hospital</p>
      </aside>

      <main className="flex flex-col items-center justify-center px-4 py-10 sm:px-8">
        <div className="mb-6 flex w-full max-w-md items-center justify-between">
          <Link to="/" className="inline-flex items-center gap-1.5 text-sm font-medium text-ink-2 hover:text-brand-800">
            <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to home
          </Link>
          <Link to={crossLink.to} className="text-sm font-semibold text-brand-700 hover:underline">
            {crossLink.label}
          </Link>
        </div>
        <div className="w-full max-w-md rounded-2xl border border-line bg-surface p-6 sm:p-8">
          <div className="mb-6 flex items-center gap-3">
            <BrandMark className="lg:hidden" />
            <div>
              <h1 className="text-title text-ink">{title}</h1>
              <p className="text-sm text-ink-3">{subtitle}</p>
            </div>
          </div>
          {children}
        </div>
      </main>
    </div>
  );
}
