import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "@/api/client";
import { AvailabilityEditor, validateWindows } from "@/features/staff/admin/AvailabilityEditor";
import { AdminUsersPage } from "@/features/staff/admin/AdminUsersPage";
import { TemporaryPasswordDialog } from "@/features/staff/admin/TemporaryPasswordDialog";
import { MessagesPage } from "@/features/patient/MessagesPage";
import { PatientBillingPage } from "@/features/patient/PatientBillingPage";
import { PrescriptionsPage } from "@/features/patient/PrescriptionsPage";
import { ResultsPage } from "@/features/patient/ResultsPage";
import { StaffInboxPage } from "@/features/staff/StaffInboxPage";
import { validateRows } from "@/features/staff/StaffLabPage";
import type { CareTaskPatientRead, CareTaskStaffRead, UserRead } from "@/types/api";

let currentUser: Pick<UserRead, "id" | "role" | "full_name" | "email"> = { id: "u1", role: "patient", full_name: "Pat", email: "p@example.com" };
vi.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: currentUser, loading: false, isStaff: currentUser.role !== "patient" }) }));

vi.mock("@/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/client")>();
  const fn = () => vi.fn();
  return {
    ...actual,
    api: {
      ...actual.api,
      doctors: { ...actual.api.doctors, list: fn() },
      care: { ...actual.api.care, myTasks: fn(), markRead: fn(), patientReply: fn(), cancel: fn(), createTask: fn(), inbox: fn(), staffReply: fn(), update: fn() },
      lab: { ...actual.api.lab, mine: fn() },
      pharmacy: { ...actual.api.pharmacy, mine: fn(), requestRefill: fn() },
      billing: { ...actual.api.billing, mine: fn() },
      admin: {
        ...actual.api.admin,
        users: { ...actual.api.admin.users, list: fn(), create: fn(), update: fn() },
        doctors: { ...actual.api.admin.doctors, list: fn(), availability: fn(), replaceAvailability: fn() },
      },
    },
  };
});

const NOW = "2026-12-14T09:00:00Z";

function patientTask(over: Partial<CareTaskPatientRead> = {}): CareTaskPatientRead {
  return {
    id: "t1",
    queue: "doctor",
    kind: "question",
    subject: "Knee pain follow-up",
    status: "in_progress",
    priority: "routine",
    assigned_doctor_id: "d1",
    assigned_doctor_name: "Dr. Rao",
    consult_mode: null,
    preferred_time: null,
    scheduled_at: null,
    meeting_url: null,
    created_at: NOW,
    updated_at: NOW,
    unread_count: 1,
    messages: [{ id: "m1", author_role: "doctor", author_name: "Dr. Rao", body: "Please rest the knee.", created_at: NOW, read_by_patient_at: null }],
    ...over,
  };
}

function staffTask(): CareTaskStaffRead {
  return {
    id: "s1",
    patient_id: "p1",
    patient_name: "Asha Verma",
    patient_code: "PT-1",
    queue: "front_desk",
    kind: "question",
    subject: "Parking question",
    status: "escalated",
    priority: "soon",
    assigned_doctor_id: null,
    assigned_doctor_name: null,
    assigned_user_id: null,
    consult_mode: null,
    preferred_time: null,
    scheduled_at: null,
    meeting_url: null,
    escalate_after: NOW,
    related_id: null,
    created_at: NOW,
    updated_at: NOW,
    messages: [
      { id: "a", author_role: "patient", author_name: "Asha Verma", body: "Where do I park?", created_at: NOW, read_by_patient_at: null, visibility: "patient" },
      { id: "b", author_role: "receptionist", author_name: "Front Desk", body: "Check lot B availability first.", created_at: NOW, read_by_patient_at: null, visibility: "internal" },
    ],
  };
}

const renderAt = (ui: React.ReactElement, path = "/") => render(<MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>);

beforeEach(() => {
  currentUser = { id: "u1", role: "patient", full_name: "Pat", email: "p@example.com" };
  vi.clearAllMocks();
});
afterEach(() => cleanup());

describe("patient messages", () => {
  it("marks a thread read on open, never shows internal notes, and posts replies", async () => {
    vi.mocked(api.care.myTasks).mockResolvedValue([patientTask()]);
    vi.mocked(api.care.markRead).mockResolvedValue({ marked: 1 });
    vi.mocked(api.care.patientReply).mockResolvedValue(
      patientTask({ unread_count: 0, messages: [...patientTask().messages, { id: "m2", author_role: "patient", author_name: "Pat", body: "Thank you", created_at: NOW, read_by_patient_at: null }] })
    );
    renderAt(<MessagesPage />, "/patient/messages?task=t1");

    expect(await screen.findByText("Please rest the knee.")).toBeInTheDocument();
    await waitFor(() => expect(api.care.markRead).toHaveBeenCalledWith("t1"));
    expect(screen.queryByText(/internal note/i)).toBeNull();

    fireEvent.change(screen.getByLabelText("Your reply"), { target: { value: "Thank you" } });
    fireEvent.click(screen.getByRole("button", { name: /send reply/i }));
    await waitFor(() => expect(api.care.patientReply).toHaveBeenCalledWith("t1", "Thank you"));
    expect(await screen.findByText("Thank you")).toBeInTheDocument();
  });

  it("shows the video link only when the doctor has shared one", async () => {
    vi.mocked(api.care.myTasks).mockResolvedValue([
      patientTask({ id: "c1", kind: "consult", consult_mode: "video", unread_count: 0, meeting_url: "https://meet.example.com/abc" }),
    ]);
    renderAt(<MessagesPage />, "/patient/messages?task=c1");
    const link = await screen.findByRole("link", { name: /join video consult/i });
    expect(link).toHaveAttribute("href", "https://meet.example.com/abc");
    cleanup();

    vi.mocked(api.care.myTasks).mockResolvedValue([patientTask({ id: "c2", kind: "consult", consult_mode: "video", unread_count: 0, meeting_url: null })]);
    renderAt(<MessagesPage />, "/patient/messages?task=c2");
    expect(await screen.findByText("Doctor will share a time.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /join video consult/i })).toBeNull();
  });
});

describe("test results", () => {
  it("renders released results with semantic flags and offers to ask the doctor", async () => {
    vi.mocked(api.lab.mine).mockResolvedValue([
      {
        id: "o1",
        test_name: "Lipid profile",
        status: "released",
        ordering_doctor_name: "Dr. Rao",
        prep_instructions: null,
        scheduled_at: null,
        released_at: NOW,
        results: [
          { id: "r1", analyte: "HDL Cholesterol", value: "46", unit: "mg/dL", reference_range: "> 40", flag: "normal", released_at: NOW },
          { id: "r2", analyte: "Total Cholesterol", value: "214", unit: "mg/dL", reference_range: "< 200", flag: "high", released_at: NOW },
        ],
      },
    ]);
    vi.mocked(api.doctors.list).mockResolvedValue([]);
    renderAt(<ResultsPage />);
    const table = await screen.findByRole("table", { name: /lipid profile results/i });
    const rows = within(table).getAllByRole("row");
    expect(within(rows[1]).getByText("Normal").closest("[data-flag]")).toHaveAttribute("data-flag", "normal");
    expect(within(rows[2]).getByText("High").closest("[data-flag]")).toHaveAttribute("data-flag", "high");
    expect(within(rows[2]).getByText("< 200")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /ask my doctor about these/i }));
    expect(await screen.findByRole("dialog", { name: /new message/i })).toBeInTheDocument();
    expect(screen.getByDisplayValue("Question about my Lipid profile results")).toBeInTheDocument();
  });
});

describe("prescriptions", () => {
  it("asks for confirmation before requesting a refill", async () => {
    vi.mocked(api.pharmacy.mine).mockResolvedValue([
      { id: "rx1", doctor_name: "Dr. Rao", issued_at: NOW, status: "ready", items: [{ drug: "Atorvastatin", strength: "10 mg" }], pharmacy_note: "Collect at counter 2", quote_total: 480 },
    ]);
    vi.mocked(api.pharmacy.requestRefill).mockResolvedValue(patientTask({ id: "rf1", queue: "pharmacy", kind: "refill" }));
    renderAt(<PrescriptionsPage />);
    expect(await screen.findByText("Atorvastatin")).toBeInTheDocument();
    expect(screen.getByText("Collect at counter 2")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /request refill/i }));
    expect(api.pharmacy.requestRefill).not.toHaveBeenCalled();
    const dialog = await screen.findByRole("dialog", { name: /request a refill/i });
    fireEvent.click(within(dialog).getByRole("button", { name: /request refill/i }));
    await waitFor(() => expect(api.pharmacy.requestRefill).toHaveBeenCalledWith("rx1"));
    expect(await screen.findByText(/refill requested/i)).toBeInTheDocument();
  });
});

describe("bills", () => {
  it("explains paying at the counter and routes questions to billing", async () => {
    vi.mocked(api.billing.mine).mockResolvedValue([
      { id: "i1", visit_id: null, appointment_id: null, items: [{ description: "Consultation", amount: 800 }], total: 800, insurance_covered: 300, patient_due: 500, status: "unpaid", due_date: "2026-12-30", created_at: NOW, payments: [] },
    ]);
    vi.mocked(api.doctors.list).mockResolvedValue([]);
    vi.mocked(api.care.createTask).mockResolvedValue(patientTask({ id: "b1", queue: "billing", kind: "billing_query" }));
    renderAt(<PatientBillingPage />);
    expect(await screen.findByText(/pay at the hospital billing counter/i)).toBeInTheDocument();
    expect(screen.getByText(/no online payment/i)).toBeInTheDocument();
    expect(screen.getAllByText("Rs 500").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: /ask billing/i }));
    const dialog = await screen.findByRole("dialog", { name: /new message/i });
    fireEvent.change(within(dialog).getByLabelText(/^message/i), { target: { value: "Is insurance applied?" } });
    fireEvent.click(within(dialog).getByRole("button", { name: /send message/i }));
    await waitFor(() => expect(api.care.createTask).toHaveBeenCalled());
    expect(vi.mocked(api.care.createTask).mock.calls[0][0]).toMatchObject({ queue: "billing", kind: "billing_query", message: "Is insurance applied?" });
  });
});

describe("staff inbox", () => {
  it("marks internal notes clearly and sends with the chosen visibility", async () => {
    currentUser = { id: "u9", role: "receptionist", full_name: "Front Desk", email: "fd@example.com" };
    vi.mocked(api.care.inbox).mockResolvedValue([staffTask()]);
    vi.mocked(api.care.staffReply).mockResolvedValue(staffTask());
    renderAt(<StaffInboxPage />, "/staff/inbox?task=s1");

    expect(await screen.findByText("Check lot B availability first.")).toBeInTheDocument();
    expect(screen.getByText(/internal note, not visible to patient/i)).toBeInTheDocument();
    expect(screen.getByText("Where do I park?").closest("li")).toHaveAttribute("data-visibility", "patient");
    expect(screen.getByText("Check lot B availability first.").closest("li")).toHaveAttribute("data-visibility", "internal");

    const patientRadio = screen.getByRole("radio", { name: /patient-visible/i });
    const internalRadio = screen.getByRole("radio", { name: /internal note/i });
    expect(patientRadio).toBeChecked();
    expect(screen.getByRole("button", { name: /send to patient/i })).toBeInTheDocument();

    fireEvent.click(internalRadio);
    expect(internalRadio).toBeChecked();
    fireEvent.change(screen.getByLabelText("Message"), { target: { value: "Call parking office" } });
    fireEvent.click(screen.getByRole("button", { name: /save internal note/i }));
    await waitFor(() => expect(api.care.staffReply).toHaveBeenCalledWith("s1", "Call parking office", "internal"));
  });
});

describe("admin temporary password", () => {
  it("shows the password once with a copy control and warning, then it is gone", () => {
    const onClose = vi.fn();
    const { rerender } = render(<TemporaryPasswordDialog email="new@x.org" password="Tmp-Pass-123" onClose={onClose} />);
    const dialog = screen.getByRole("dialog", { name: /temporary password/i });
    expect(within(dialog).getByText("Tmp-Pass-123")).toBeInTheDocument();
    expect(within(dialog).getByText(/shown only once/i)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: /copy/i })).toBeInTheDocument();
    rerender(<TemporaryPasswordDialog email={null} password={null} onClose={onClose} />);
    expect(screen.queryByText("Tmp-Pass-123")).toBeNull();
  });

  it("creating a staff account reveals the password once and clears it on close", async () => {
    currentUser = { id: "admin1", role: "admin", full_name: "Admin", email: "a@x.org" };
    vi.mocked(api.admin.users.list).mockResolvedValue([]);
    vi.mocked(api.admin.doctors.list).mockResolvedValue([]);
    vi.mocked(api.admin.users.create).mockResolvedValue({
      user: { id: "n1", email: "pharma@x.org", full_name: "New Pharmacist", role: "pharmacist", is_active: true, created_at: NOW },
      temporary_password: "S3cret-Once-Only",
    });
    renderAt(<AdminUsersPage />);
    fireEvent.click(await screen.findByRole("button", { name: /create staff account/i }));
    const form = await screen.findByRole("dialog", { name: /create staff account/i });
    fireEvent.change(within(form).getByLabelText(/full name/i), { target: { value: "New Pharmacist" } });
    fireEvent.change(within(form).getByLabelText(/work email/i), { target: { value: "pharma@x.org" } });
    fireEvent.change(within(form).getByLabelText(/^role/i), { target: { value: "pharmacist" } });
    fireEvent.click(within(form).getByRole("button", { name: /create account/i }));

    expect(await screen.findByText("S3cret-Once-Only")).toBeInTheDocument();
    expect(api.admin.users.create).toHaveBeenCalledWith({ email: "pharma@x.org", full_name: "New Pharmacist", role: "pharmacist", doctor_id: null });
    fireEvent.click(screen.getByRole("button", { name: /i have saved it/i }));
    await waitFor(() => expect(screen.queryByText("S3cret-Once-Only")).toBeNull());
  });
});

describe("availability editor", () => {
  it("validates order and overlaps before saving", () => {
    const base = { slot_duration_minutes: 30, is_available: true, day_of_week: 1 };
    expect(validateWindows([{ ...base, start_time: "09:00", end_time: "09:00" }])).toMatch(/end time must be after/i);
    expect(validateWindows([{ ...base, start_time: "09:00", end_time: "12:00" }, { ...base, start_time: "11:00", end_time: "13:00" }])).toMatch(/overlaps/i);
    expect(validateWindows([{ ...base, start_time: "09:00", end_time: "12:00" }, { ...base, day_of_week: 2, start_time: "11:00", end_time: "13:00" }])).toBeNull();
    expect(validateWindows([{ ...base, start_time: "09:00", end_time: "12:00" }, { ...base, start_time: "12:00", end_time: "13:00" }])).toBeNull();
  });

  it("blocks an overlapping save and sends a bare list when valid", async () => {
    vi.mocked(api.admin.doctors.availability).mockResolvedValue([
      { id: "w1", day_of_week: 0, start_time: "09:00:00", end_time: "12:00:00", slot_duration_minutes: 30, is_available: true },
    ]);
    vi.mocked(api.admin.doctors.replaceAvailability).mockResolvedValue([]);
    render(<AvailabilityEditor doctorId="d1" />);
    await screen.findByLabelText("Start time 1");

    fireEvent.click(screen.getByRole("button", { name: /add window/i }));
    // New window defaults to Monday 09:00-13:00, which overlaps the existing 09:00-12:00.
    fireEvent.click(screen.getByRole("button", { name: /save availability/i }));
    expect(await screen.findByText(/overlaps/i)).toBeInTheDocument();
    expect(api.admin.doctors.replaceAvailability).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("Day 2"), { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: /save availability/i }));
    await waitFor(() => expect(api.admin.doctors.replaceAvailability).toHaveBeenCalled());
    const body = vi.mocked(api.admin.doctors.replaceAvailability).mock.calls[0][1];
    expect(Array.isArray(body)).toBe(true);
    expect(body).toHaveLength(2);
  });
});

describe("lab result rows", () => {
  it("needs a test name and value on every used row", () => {
    const row = (analyte: string, value: string) => ({ analyte, value, unit: "", reference_range: "", flag: "" });
    expect(validateRows([row("", ""), row("", "")]).error).toMatch(/at least one/i);
    expect(validateRows([row("Hb", "")]).error).toMatch(/Row 1/);
    const ok = validateRows([row("Hb", "13.8"), row("", "")]);
    expect(ok.error).toBeNull();
    expect(ok.results).toEqual([{ analyte: "Hb", value: "13.8", unit: null, reference_range: null, flag: null }]);
  });
});
