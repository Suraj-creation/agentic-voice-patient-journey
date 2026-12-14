import { CalendarPlus, Clock, MapPin, Stethoscope } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, api } from "@/api/client";
import { EmptyState, ErrorAlert, LoadingState } from "@/components/common/FeedbackStates";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { DepartmentRead, DoctorAvailabilityRead, DoctorRead } from "@/types/api";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function DoctorDirectoryPage() {
  const [departments, setDepartments] = useState<DepartmentRead[]>([]);
  const [doctors, setDoctors] = useState<DoctorRead[]>([]);
  const [selectedDept, setSelectedDept] = useState("");
  const [availabilityMap, setAvailabilityMap] = useState<Record<string, DoctorAvailabilityRead[]>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    Promise.all([
      api.departments.list(),
      api.doctors.list(selectedDept ? { departmentId: selectedDept } : undefined),
    ])
      .then(([depts, docs]) => {
        setDepartments(depts);
        setDoctors(docs);
      })
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Failed to load directory."))
      .finally(() => setLoading(false));
  }, [selectedDept]);

  const loadAvailability = async (doctorId: string) => {
    try {
      const windows = await api.doctors.availability(doctorId);
      setAvailabilityMap((prev) => ({ ...prev, [doctorId]: windows }));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load availability.");
    }
  };

  const deptMap = new Map(departments.map((d) => [d.id, d]));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Doctor Directory</h1>
          <p className="text-xs text-muted-foreground">
            Browse hospital departments, specialisations, and weekly clinic hours.
          </p>
        </div>
        <select
          aria-label="Filter by department"
          value={selectedDept}
          onChange={(e) => setSelectedDept(e.target.value)}
          className="h-9 rounded-md border border-input bg-background px-3 text-xs"
        >
          <option value="">All Departments</option>
          {departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name} ({d.code})
            </option>
          ))}
        </select>
      </div>

      <ErrorAlert message={error} />

      {loading ? (
        <LoadingState message="Loading doctors..." />
      ) : doctors.length === 0 ? (
        <EmptyState
          title="No Doctors Found"
          description="No active doctors match the selected department filter."
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {doctors.map((doc) => {
            const dept = deptMap.get(doc.department_id);
            const windows = availabilityMap[doc.id];
            return (
              <Card key={doc.id}>
                <CardHeader className="pb-2">
                  <CardTitle className="flex items-center justify-between text-base">
                    <span className="flex items-center gap-2">
                      <Stethoscope className="h-4 w-4 text-primary" />
                      {doc.full_name}
                    </span>
                    <Badge variant="outline">{doc.specialisation}</Badge>
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-3 text-xs">
                  <div className="flex items-center gap-2 text-muted-foreground">
                    <MapPin className="h-3.5 w-3.5" />
                    <span>
                      {dept?.name || "Department"}
                      {dept?.floor_location ? ` · ${dept.floor_location}` : ""}
                    </span>
                  </div>

                  {windows ? (
                    <div className="space-y-1 rounded-md bg-slate-50 p-2.5">
                      <div className="font-semibold text-slate-800">Weekly Availability</div>
                      {windows.length === 0 ? (
                        <p className="text-muted-foreground">No clinic windows configured.</p>
                      ) : (
                        windows.map((w) => (
                          <div key={w.id} className="flex justify-between text-slate-700">
                            <span>{WEEKDAYS[w.day_of_week] ?? `Day ${w.day_of_week}`}</span>
                            <span>
                              {w.start_time.slice(0, 5)} – {w.end_time.slice(0, 5)} (
                              {w.slot_duration_minutes}m)
                            </span>
                          </div>
                        ))
                      )}
                    </div>
                  ) : null}

                  <div className="flex flex-wrap gap-2 pt-1">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => loadAvailability(doc.id)}
                      className="gap-1.5"
                    >
                      <Clock className="h-3.5 w-3.5" /> View Availability
                    </Button>
                    <Link to={`/patient/appointments/book?doctorId=${doc.id}`}>
                      <Button size="sm" className="gap-1.5">
                        <CalendarPlus className="h-3.5 w-3.5" /> Book Slot
                      </Button>
                    </Link>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
