import { RefreshCw } from "lucide-react";
import { useMemo } from "react";

import { api } from "@/api/client";
import { BarList, ChartCard, ColumnChart, type Point } from "@/components/charts/charts";
import { ErrorAlert, LoadingState } from "@/components/common/FeedbackStates";
import { PageHeader } from "@/components/common/PageHeader";
import { StatGrid, StatTile } from "@/components/common/StatTile";
import { Button } from "@/components/ui/button";
import { QUEUE_LABEL, inr } from "@/lib/care";
import { humanize } from "@/lib/format";
import { formatDateOnly } from "@/lib/hospitalTime";
import { useLoad } from "@/lib/useLoad";
import type { CareQueue } from "@/types/api";

function shortDay(date: string): string {
  const d = new Date(`${date.slice(0, 10)}T00:00:00Z`);
  return new Intl.DateTimeFormat("en-IN", { timeZone: "UTC", day: "numeric", month: "short" }).format(d);
}

export function AdminDashboardPage() {
  const { data, loading, error, reload } = useLoad(() => api.admin.overview(), [], "Could not load the dashboard.");

  const perDay: Point[] = useMemo(
    () => (data?.appointments_per_day ?? []).map((d) => ({ label: shortDay(d.date), full: formatDateOnly(d.date), value: d.count })),
    [data]
  );
  const byDept: Point[] = useMemo(
    () => [...(data?.appointments_by_department ?? [])].sort((a, b) => b.count - a.count).map((d) => ({ label: d.name, value: d.count })),
    [data]
  );
  const byQueue: Point[] = useMemo(
    () => Object.entries(data?.open_care_tasks_by_queue ?? {}).map(([q, n]) => ({ label: QUEUE_LABEL[q as CareQueue] ?? humanize(q), value: n })),
    [data]
  );
  const byReg: Point[] = useMemo(
    () => Object.entries(data?.registrations_by_status ?? {}).map(([s, n]) => ({ label: humanize(s), value: n })),
    [data]
  );

  if (loading && !data) return <LoadingState message="Loading dashboard" />;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Administration dashboard"
        description="Hospital activity at a glance."
        actions={
          <Button variant="outline" size="sm" className="gap-1.5" onClick={() => void reload()} disabled={loading}>
            <RefreshCw className={loading ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"} aria-hidden="true" />
            Refresh
          </Button>
        }
      />
      <ErrorAlert message={error} />
      {data && (
        <>
          <StatGrid>
            <StatTile label="Patients" value={data.counts.patients} to="/staff/admin/users" />
            <StatTile label="Doctors" value={data.counts.active_doctors} hint={`${data.counts.doctors} on record`} to="/staff/admin/directory" />
            <StatTile label="Appointments today" value={data.appointments_today} to="/staff/appointments" />
            <StatTile label="Staff accounts" value={data.counts.staff_users} to="/staff/admin/users" />
          </StatGrid>
          <StatGrid>
            <StatTile label="Escalated requests" value={data.escalated_tasks} tone={data.escalated_tasks > 0 ? "danger" : "default"} hint="Waiting longer than expected" to="/staff/inbox" />
            <StatTile label="Unpaid invoices" value={inr(data.unpaid_invoice_total)} tone={data.unpaid_invoice_total > 0 ? "warning" : "default"} to="/staff/billing" />
            <StatTile label="Results to release" value={data.lab_results_awaiting_release} tone={data.lab_results_awaiting_release > 0 ? "warning" : "default"} to="/staff/lab" />
            <StatTile label="Departments" value={data.counts.departments} to="/staff/admin/directory" />
          </StatGrid>

          <div className="grid gap-4 lg:grid-cols-2">
            <div className="lg:col-span-2">
              <ChartCard title="Appointments per day" description="Last 14 days, hospital local dates.">
                <ColumnChart title="Appointments per day" data={perDay} unit="Appointments" labelEvery={2} />
              </ChartCard>
            </div>
            <ChartCard title="Appointments by department">
              <BarList title="Appointments by department" data={byDept} unit="Appointments" />
            </ChartCard>
            <ChartCard title="Open care requests by queue">
              <BarList title="Open care requests by queue" data={byQueue} unit="Open requests" />
            </ChartCard>
            <ChartCard title="Registrations by status">
              <BarList title="Registrations by status" data={byReg} unit="Registrations" />
            </ChartCard>
          </div>
        </>
      )}
    </div>
  );
}
