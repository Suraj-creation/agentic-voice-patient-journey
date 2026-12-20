import {
  ArrowRight,
  Bell,
  CalendarCheck,
  ClipboardCheck,
  FileText,
  Languages,
  MapPin,
  MessageCircle,
  ShieldCheck,
  Stethoscope,
  Ticket,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { api } from "@/api/client";
import { BrandMark } from "@/components/common/BrandMark";
import { ButtonLink } from "@/components/ui/button";
import { useAuth } from "@/context/AuthContext";
import type { DepartmentRead } from "@/types/api";

const STEPS = [
  { title: "Ask a question", text: "Type or speak to the Care Assistant about departments, preparation and timings.", icon: MessageCircle },
  { title: "Book your visit", text: "See open times for your doctor and confirm in a few taps.", icon: CalendarCheck },
  { title: "Register ahead", text: "Share your details before you arrive so the front desk can verify them.", icon: ClipboardCheck },
  { title: "Check in and wait well", text: "Check in on arrival and watch your place in the queue move.", icon: Ticket },
  { title: "Go home with clear instructions", text: "Doctor-approved discharge instructions, in your language where available.", icon: FileText },
  { title: "Stay on track", text: "Follow-up dates and reminders in one place.", icon: Bell },
];

export function LandingPage() {
  const { user, isStaff } = useAuth();
  const [departments, setDepartments] = useState<DepartmentRead[]>([]);

  useEffect(() => {
    let cancelled = false;
    api.departments
      .list()
      .then((list) => {
        if (!cancelled) setDepartments(list.filter((d) => d.is_active));
      })
      .catch(() => {
        // The departments strip is optional: hide it when the list is unavailable.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const portalPath = isStaff ? "/staff" : "/patient";

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="sticky top-0 z-20 border-b border-line bg-surface/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <Link to="/" className="flex min-w-0 items-center gap-2.5" aria-label="Purposive Multispeciality Hospital home">
            <BrandMark />
            <span className="truncate text-[15px] font-semibold tracking-tight">Purposive Multispeciality Hospital</span>
          </Link>
          <nav aria-label="Account" className="flex shrink-0 items-center gap-2">
            {user ? (
              <ButtonLink to={portalPath} size="sm">
                Open {isStaff ? "staff console" : "my portal"} <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </ButtonLink>
            ) : (
              <>
                <ButtonLink to="/staff/login" variant="ghost" size="sm" className="hidden sm:inline-flex">
                  Staff sign in
                </ButtonLink>
                <ButtonLink to="/login" size="sm">
                  Patient sign in
                </ButtonLink>
              </>
            )}
          </nav>
        </div>
      </header>

      <main>
        <section className="bg-brand-50">
          <div className="mx-auto grid max-w-6xl gap-10 px-4 py-14 sm:px-6 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] lg:items-center lg:py-20">
            <div className="space-y-6">
              <p className="inline-flex items-center gap-2 rounded-full bg-warm-100 px-3 py-1 text-sm font-semibold text-warm-700">
                <Languages className="h-4 w-4" aria-hidden="true" /> Support in your own language
              </p>
              <h1 className="text-4xl font-bold leading-[1.1] tracking-tight text-ink sm:text-5xl">
                Your care, clear at every step of your hospital visit.
              </h1>
              <p className="max-w-xl text-lg leading-relaxed text-ink-2">
                Book appointments, register before you arrive, follow your place in the queue and keep
                your discharge instructions and follow-ups together, all with Purposive Multispeciality Hospital.
              </p>
              <div className="flex flex-wrap gap-3">
                <ButtonLink to={user && !isStaff ? "/patient" : "/login"} size="lg">
                  {user && !isStaff ? "Open my portal" : "Sign in or register"} <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </ButtonLink>
                <ButtonLink to="/hospital-map" variant="outline" size="lg">
                  <MapPin className="h-4 w-4" aria-hidden="true" /> Hospital map
                </ButtonLink>
                <ButtonLink to={user && isStaff ? "/staff" : "/staff/login"} variant="ghost" size="lg">
                  Hospital staff
                </ButtonLink>
              </div>
            </div>

            <ol aria-label="How a visit works" className="space-y-0 rounded-2xl border border-line bg-surface p-6">
              {STEPS.slice(0, 5).map((s, i, arr) => (
                <li key={s.title} className="relative flex gap-4 pb-6 last:pb-0">
                  {i < arr.length - 1 && (
                    <span className="absolute left-[19px] top-10 h-[calc(100%-2.5rem)] w-px bg-brand-200" aria-hidden="true" />
                  )}
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-brand-700 text-white">
                    <s.icon className="h-[18px] w-[18px]" aria-hidden="true" />
                  </span>
                  <div className="pt-0.5">
                    <div className="font-semibold text-ink">{s.title}</div>
                    <div className="text-sm text-ink-3">{s.text}</div>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-4 py-16 sm:px-6">
          <h2 className="text-title text-ink">What you can do online</h2>
          <p className="mt-1 max-w-2xl text-body text-ink-3">
            Everything for your visit sits in one place, from the first question to the follow-up.
          </p>
          <div className="mt-8 grid gap-x-8 gap-y-8 sm:grid-cols-2 lg:grid-cols-3">
            {STEPS.map((s) => (
              <div key={s.title} className="flex gap-3">
                <s.icon className="mt-1 h-5 w-5 shrink-0 text-brand-700" aria-hidden="true" />
                <div>
                  <h3 className="font-semibold text-ink">{s.title}</h3>
                  <p className="mt-1 text-sm leading-relaxed text-ink-3">{s.text}</p>
                </div>
              </div>
            ))}
          </div>
        </section>

        {departments.length > 0 && (
          <section className="border-y border-line bg-surface">
            <div className="mx-auto max-w-6xl px-4 py-14 sm:px-6">
              <h2 className="text-title text-ink">Our departments</h2>
              <ul className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {departments.map((d) => (
                  <li key={d.id} className="flex items-start gap-3 rounded-xl border border-line bg-canvas p-4">
                    <Stethoscope className="mt-0.5 h-5 w-5 shrink-0 text-brand-700" aria-hidden="true" />
                    <div className="min-w-0">
                      <div className="font-semibold text-ink">{d.name}</div>
                      {d.description && <p className="mt-0.5 text-sm text-ink-3">{d.description}</p>}
                      {d.floor_location && <p className="mt-1 text-caption font-medium text-brand-800">{d.floor_location}</p>}
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          </section>
        )}

        <section className="mx-auto max-w-6xl px-4 py-14 sm:px-6">
          <div className="flex flex-wrap items-center justify-between gap-6 rounded-2xl bg-brand-800 p-8 text-white sm:p-10">
            <div className="max-w-xl space-y-2">
              <h2 className="text-2xl font-semibold tracking-tight text-white">Ready for your next visit?</h2>
              <p className="flex items-start gap-2 text-brand-50">
                <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
                Your records are visible only to you and the care team looking after you.
              </p>
            </div>
            <ButtonLink to={user && !isStaff ? "/patient" : "/login"} size="lg" variant="warm">
              {user && !isStaff ? "Open my portal" : "Get started"} <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </ButtonLink>
          </div>
        </section>
      </main>

      <footer className="border-t border-line bg-surface">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-6 text-sm text-ink-3 sm:px-6">
          <span>Purposive Multispeciality Hospital</span>
          <span>Online care is not for emergencies. In an emergency, go to the nearest emergency department.</span>
        </div>
      </footer>
    </div>
  );
}
