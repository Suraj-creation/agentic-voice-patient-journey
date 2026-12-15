import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "@/api/client";
import { filterNav, findActive } from "@/components/common/nav";
import { AuthProvider } from "@/context/AuthContext";
import { PATIENT_NAV } from "@/features/patient/nav";
import { PatientPortalLayout } from "@/features/patient/PatientPortalLayout";
import { StaffPortalLayout } from "@/features/staff/StaffPortalLayout";
import { STAFF_NAV } from "@/features/staff/nav";
import type { UserRole } from "@/types/api";

vi.mock("@/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/client")>();
  return {
    ...actual,
    getStoredToken: vi.fn(() => "jwt"),
    setStoredToken: vi.fn(),
    api: {
      ...actual.api,
      auth: { ...actual.api.auth, me: vi.fn() },
      notifications: { ...actual.api.notifications, list: vi.fn(), markRead: vi.fn() },
    },
  };
});

const labelsFor = (role: UserRole) =>
  filterNav(STAFF_NAV, role).flatMap((g) => g.items.map((i) => i.label));

function user(role: UserRole) {
  return {
    id: "u",
    email: "x@example.com",
    full_name: "Test User",
    role,
    is_active: true,
    created_at: "2026-12-14T00:00:00Z",
    updated_at: "2026-12-14T00:00:00Z",
  };
}

describe("navigation structure", () => {
  it("groups the patient portal as the contract describes", () => {
    expect(PATIENT_NAV.map((g) => g.label)).toEqual([
      "Assistant",
      "My care",
      "My journey",
      "Find care",
      "Account",
    ]);
    const journey = PATIENT_NAV.find((g) => g.id === "journey")!;
    expect(journey.items.map((i) => i.label)).toEqual([
      "Journey",
      "Registration",
      "Visit & queue",
      "Discharge",
      "Follow-ups",
    ]);
  });

  it("filters staff entries by role", () => {
    expect(labelsFor("receptionist")).toEqual([
      "Overview",
      "Queue",
      "Appointments",
      "Registrations",
      "Patients",
      "Inbox",
    ]);
    expect(labelsFor("nurse")).toEqual(["Overview", "Queue", "Discharge", "Follow-ups", "Patients", "Inbox"]);
    expect(labelsFor("doctor")).toEqual([
      "Overview",
      "Queue",
      "Appointments",
      "Discharge",
      "Follow-ups",
      "Patients",
      "Inbox",
      "Lab",
      "Pharmacy",
    ]);
    expect(labelsFor("admin")).toEqual([
      "Overview",
      "Queue",
      "Appointments",
      "Registrations",
      "Discharge",
      "Follow-ups",
      "Patients",
      "Inbox",
      "Lab",
      "Pharmacy",
      "Billing",
      "Dashboard",
      "Directory",
      "People",
      "Knowledge base",
      "Audit log",
      "Agent traces",
      "System & data",
    ]);
  });

  it("gives pharmacist, lab and billing roles the inbox and their own service page only", () => {
    expect(labelsFor("pharmacist")).toEqual(["Inbox", "Pharmacy"]);
    expect(labelsFor("lab_technician")).toEqual(["Inbox", "Lab"]);
    expect(labelsFor("billing")).toEqual(["Inbox", "Billing"]);
  });

  it("shows administration pages to admins only", () => {
    for (const role of ["receptionist", "nurse", "doctor", "pharmacist", "lab_technician", "billing"] as UserRole[]) {
      expect(filterNav(STAFF_NAV, role).some((g) => g.id === "admin")).toBe(false);
    }
    expect(filterNav(STAFF_NAV, "admin").find((g) => g.id === "admin")?.items).toHaveLength(7);
  });

  it("keeps only unrestricted entries when the role is unknown", () => {
    expect(filterNav(STAFF_NAV, undefined).flatMap((g) => g.items.map((i) => i.label))).toEqual(["Inbox"]);
  });

  it("lists the new patient pages under My care", () => {
    const care = PATIENT_NAV.find((g) => g.id === "care")!;
    expect(care.items.map((i) => i.label)).toEqual([
      "Overview",
      "Appointments",
      "Messages",
      "Test results",
      "Prescriptions",
      "Bills & payments",
    ]);
  });

  it("finds the most specific active entry, including nested pages", () => {
    expect(findActive(PATIENT_NAV, "/patient/appointments/book")?.item.label).toBe("Appointments");
    expect(findActive(PATIENT_NAV, "/patient")?.item.label).toBe("Overview");
    expect(findActive(STAFF_NAV, "/staff/patients/abc")?.item.label).toBe("Patients");
  });
});

describe("portal layouts", () => {
  beforeEach(() => {
    vi.mocked(api.notifications.list).mockResolvedValue([]);
  });
  afterEach(() => cleanup());

  const renderStaff = (role: UserRole, path: string) => {
    vi.mocked(api.auth.me).mockResolvedValue(user(role));
    return render(
      <AuthProvider>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/staff" element={<StaffPortalLayout />}>
              <Route index element={<div>Overview page</div>} />
              <Route path="queue" element={<div>Queue page</div>} />
              <Route path="registrations" element={<div>Registrations page</div>} />
              <Route path="inbox" element={<div>Inbox page</div>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );
  };

  it("shows only permitted staff links for a nurse", async () => {
    renderStaff("nurse", "/staff");
    const nav = await screen.findByRole("navigation", { name: "Staff console" });
    expect(within(nav).getByRole("link", { name: "Queue" })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: "Discharge" })).toBeInTheDocument();
    expect(within(nav).queryByRole("link", { name: "Registrations" })).toBeNull();
    expect(within(nav).queryByRole("link", { name: "Appointments" })).toBeNull();
  });

  it("redirects a role away from a page it cannot use", async () => {
    renderStaff("billing", "/staff/registrations");
    expect(await screen.findByText("Inbox page")).toBeInTheDocument();
    expect(screen.queryByText("Registrations page")).toBeNull();
  });

  it("renders grouped, collapsible patient navigation with a notification bell", async () => {
    vi.mocked(api.auth.me).mockResolvedValue(user("patient"));
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/patient/journey"]}>
          <Routes>
            <Route path="/patient" element={<PatientPortalLayout />}>
              <Route path="journey" element={<div>Journey page</div>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );
    const nav = await screen.findByRole("navigation", { name: "Patient portal" });
    expect(within(nav).getAllByText("My care").length).toBeGreaterThan(0);
    expect(within(nav).getAllByText("My journey").length).toBeGreaterThan(0);
    expect(within(nav).getByRole("link", { name: "Visit & queue" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /notifications/i })).toBeInTheDocument();
    await waitFor(() => expect(api.notifications.list).toHaveBeenCalled());
  });
});
