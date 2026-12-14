import {
  Activity,
  ArrowRight,
  Bell,
  Calendar,
  CheckCircle2,
  ClipboardCheck,
  Database,
  FileText,
  MessageSquare,
  RefreshCw,
  ShieldCheck,
  Stethoscope,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, api } from "@/api/client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useAuth } from "@/context/AuthContext";
import type { HealthResponse } from "@/types/health";

const JOURNEY_STAGES = [
  {
    step: "1",
    title: "Initial Enquiry",
    description: "Multilingual assistant guidance on departments, preparation, and FAQs.",
    icon: MessageSquare,
  },
  {
    step: "2",
    title: "Appointment Booking",
    description: "Real-time slot discovery, concurrency-safe booking, and rescheduling.",
    icon: Calendar,
  },
  {
    step: "3",
    title: "Patient Registration",
    description: "Digital pre-registration intake, consent capture, and staff verification.",
    icon: ClipboardCheck,
  },
  {
    step: "4",
    title: "Hospital Visit & Queue",
    description: "Arrival check-in, sequential queue tickets, and live wait-position updates.",
    icon: Stethoscope,
  },
  {
    step: "5",
    title: "Discharge",
    description: "Clinician-approved discharge instructions and visit summary.",
    icon: FileText,
  },
  {
    step: "6",
    title: "Follow-Up & Reminders",
    description: "Scheduled follow-up visits and persistent reminder notifications.",
    icon: Bell,
  },
];

export function LandingPage() {
  const { user, isStaff } = useAuth();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [checking, setChecking] = useState(false);
  const [fetchError, setFetchError] = useState<string | null>(null);

  const checkHealth = useCallback(async () => {
    setChecking(true);
    setFetchError(null);
    try {
      const data = await api.health.check();
      setHealth(data);
    } catch (err) {
      setHealth(null);
      if (err instanceof ApiError && err.status === 503) {
        setFetchError(
          "Backend API is running, but the configured database is currently disconnected."
        );
      } else {
        setFetchError("Backend API unreachable at /api/v1/health");
      }
    } finally {
      setChecking(false);
    }
  }, []);

  useEffect(() => {
    checkHealth();
  }, [checkHealth]);

  const isHealthy = health?.status === "ok" && health?.database === "connected";

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-4">
          <div className="flex items-center gap-2.5">
            <Activity className="h-6 w-6 text-primary" />
            <span className="text-base font-bold tracking-tight">
              Patient Journey Assistant
            </span>
            <Badge variant="secondary" className="hidden sm:inline-flex">
              Synthetic Data Only
            </Badge>
          </div>
          <div className="flex items-center gap-2">
            {user ? (
              <Link to={isStaff ? "/staff" : "/patient"}>
                <Button size="sm" className="gap-1.5">
                  Open {isStaff ? "Staff Console" : "Patient Portal"}
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </Link>
            ) : (
              <>
                <Link to="/login">
                  <Button size="sm" variant="outline">
                    Patient Portal
                  </Button>
                </Link>
                <Link to="/staff/login">
                  <Button size="sm">Staff Portal</Button>
                </Link>
              </>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-10 px-4 py-10">
        <section className="grid gap-6 lg:grid-cols-12 lg:items-center">
          <div className="space-y-4 lg:col-span-7">
            <Badge>Healthcare Workflow Platform</Badge>
            <h1 className="text-3xl font-bold tracking-tight text-slate-950 sm:text-4xl">
              Guided Multilingual Care Across Every Stage of the Hospital Visit
            </h1>
            <p className="text-sm leading-relaxed text-slate-600 sm:text-base">
              Manage appointments, pre-registration, live outpatient queues, clinician-approved
              discharge instructions, and follow-up reminders through a unified modular platform
              backed by PostgreSQL 17 and FastAPI.
            </p>
            <div className="flex flex-wrap gap-3 pt-1">
              <Link to={user && !isStaff ? "/patient" : "/login"}>
                <Button className="gap-2">
                  Enter Patient Portal <ArrowRight className="h-4 w-4" />
                </Button>
              </Link>
              <Link to={user && isStaff ? "/staff" : "/staff/login"}>
                <Button variant="outline" className="gap-2">
                  Hospital Staff Dashboard
                </Button>
              </Link>
              <Button variant="ghost" onClick={checkHealth} disabled={checking} className="gap-2">
                <RefreshCw className={`h-4 w-4 ${checking ? "animate-spin" : ""}`} />
                Check API Health
              </Button>
            </div>
          </div>

          <Card className="lg:col-span-5">
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center justify-between text-base">
                <span className="flex items-center gap-2">
                  <Database className="h-4 w-4 text-primary" />
                  Live System Status
                </span>
                <Badge variant={isHealthy ? "success" : "warning"}>
                  {isHealthy ? "Healthy" : health ? "Degraded" : "Offline"}
                </Badge>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              {fetchError ? (
                <div className="rounded-md bg-amber-50 p-3 text-amber-900">{fetchError}</div>
              ) : health ? (
                <div className="space-y-2 rounded-md border bg-slate-50 p-3">
                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground">API Service</span>
                    <span className="flex items-center gap-1 font-medium text-emerald-700">
                      <CheckCircle2 className="h-3.5 w-3.5" /> {health.status}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground">PostgreSQL Database</span>
                    <span className="font-medium">
                      {health.database} ({health.dialect || "unknown"})
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground">Environment</span>
                    <span className="font-medium">{health.environment}</span>
                  </div>
                </div>
              ) : (
                <p className="text-muted-foreground">Checking /api/v1/health...</p>
              )}

              <div className="flex items-start gap-2 rounded-md border p-3 text-slate-600">
                <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
                <span>
                  Role-based access control protects patient and clinical records across every
                  FastAPI endpoint.
                </span>
              </div>
            </CardContent>
          </Card>
        </section>

        <section className="space-y-4">
          <div>
            <h2 className="text-lg font-semibold text-slate-900">
              6-Stage Patient Hospital Journey
            </h2>
            <p className="text-xs text-muted-foreground">
              End-to-end digital coordination for patients and hospital operations staff.
            </p>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {JOURNEY_STAGES.map((stage) => {
              const Icon = stage.icon;
              return (
                <Card key={stage.step}>
                  <CardHeader className="pb-2">
                    <CardTitle className="flex items-center gap-2 text-sm">
                      <span className="flex h-6 w-6 items-center justify-center rounded-full bg-primary/10 text-xs font-bold text-primary">
                        {stage.step}
                      </span>
                      <Icon className="h-4 w-4 text-primary" />
                      {stage.title}
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <p className="text-xs leading-relaxed text-muted-foreground">
                      {stage.description}
                    </p>
                  </CardContent>
                </Card>
              );
            })}
          </div>
        </section>
      </main>
    </div>
  );
}
