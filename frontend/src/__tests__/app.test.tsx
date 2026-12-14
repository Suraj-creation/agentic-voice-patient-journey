import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "@/api/client";
import { RoleGuard } from "@/components/common/RoleGuard";
import { AuthProvider } from "@/context/AuthContext";
import { AssistantChatPage } from "@/features/patient/AssistantChatPage";
import { DischargeInfoPage } from "@/features/patient/DischargeInfoPage";
import { PatientDashboardPage } from "@/features/patient/PatientDashboardPage";

vi.mock("@/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/client")>();
  return {
    ...actual,
    getStoredToken: vi.fn(),
    setStoredToken: vi.fn(),
    api: {
      ...actual.api,
      auth: {
        ...actual.api.auth,
        me: vi.fn(),
      },
      patients: {
        ...actual.api.patients,
        me: vi.fn(),
        updateMe: vi.fn(),
      },
      journeys: {
        ...actual.api.journeys,
        current: vi.fn(),
      },
      appointments: {
        ...actual.api.appointments,
        list: vi.fn(),
      },
      registrations: {
        ...actual.api.registrations,
        list: vi.fn(),
      },
      visits: {
        ...actual.api.visits,
        list: vi.fn(),
      },
      queue: {
        ...actual.api.queue,
        position: vi.fn(),
      },
      followUps: {
        ...actual.api.followUps,
        list: vi.fn(),
      },
      notifications: {
        ...actual.api.notifications,
        list: vi.fn(),
        markRead: vi.fn(),
      },
      discharge: {
        ...actual.api.discharge,
        localized: vi.fn(),
      },
      assistant: {
        ...actual.api.assistant,
        createOrResume: vi.fn(),
        messages: vi.fn(),
        sendMessage: vi.fn(),
        confirmProposal: vi.fn(),
      },
    },
  };
});

import * as apiModule from "@/api/client";

describe("Patient Journey Assistant Frontend Components", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("enforces RoleGuard redirects for anonymous and mismatched roles", async () => {
    vi.mocked(apiModule.getStoredToken).mockReturnValue(null);

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/patient"]}>
          <Routes>
            <Route
              path="/patient"
              element={
                <RoleGuard allowedRoles={["patient"]} redirectTo="/login">
                  <div>Patient Secret Area</div>
                </RoleGuard>
              }
            />
            <Route path="/login" element={<div>Patient Login Page</div>} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Patient Login Page")).toBeInTheDocument();
    });

    vi.mocked(apiModule.getStoredToken).mockReturnValue("staff-jwt");
    vi.mocked(api.auth.me).mockResolvedValue({
      id: "u-staff",
      email: "doc@hospital.example.com",
      full_name: "Dr. Elena",
      role: "doctor",
      is_active: true,
      created_at: "2026-12-14T00:00:00Z",
      updated_at: "2026-12-14T00:00:00Z",
    });

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/patient"]}>
          <Routes>
            <Route
              path="/patient"
              element={
                <RoleGuard allowedRoles={["patient"]} redirectTo="/login">
                  <div>Patient Secret Area</div>
                </RoleGuard>
              }
            />
            <Route path="/staff" element={<div>Staff Console Home</div>} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Staff Console Home")).toBeInTheDocument();
    });
  });

  it("renders PatientDashboardPage with journey, simulated wait time, and in-app notifications", async () => {
    vi.mocked(apiModule.getStoredToken).mockReturnValue("pat-jwt");
    vi.mocked(api.auth.me).mockResolvedValue({
      id: "u1",
      email: "maya@example.com",
      full_name: "Maya Sharma",
      role: "patient",
      is_active: true,
      created_at: "2026-12-14T00:00:00Z",
      updated_at: "2026-12-14T00:00:00Z",
    });
    vi.mocked(api.patients.me).mockResolvedValue({
      id: "p1",
      patient_code: "PAT-MAYA",
      user_id: "u1",
      first_name: "Maya",
      last_name: "Sharma",
      date_of_birth: null,
      phone: null,
      email: "maya@example.com",
      preferred_language: "hi",
      address: null,
      created_at: "2026-12-14T00:00:00Z",
      updated_at: "2026-12-14T00:00:00Z",
    });
    vi.mocked(api.journeys.current).mockResolvedValue({
      id: "j1",
      patient_id: "p1",
      current_stage: "VISIT",
      status: "active",
      preferred_language: "hi",
      interruption_reason: null,
      completed_at: null,
      created_at: "2026-12-14T00:00:00Z",
      updated_at: "2026-12-14T00:00:00Z",
    });
    vi.mocked(api.appointments.list).mockResolvedValue([]);
    vi.mocked(api.registrations.list).mockResolvedValue([]);
    vi.mocked(api.visits.list).mockResolvedValue([
      {
        id: "v1",
        patient_id: "p1",
        appointment_id: null,
        journey_id: "j1",
        doctor_id: "d1",
        check_in_at: "2026-12-14T08:00:00Z",
        status: "waiting",
        created_at: "2026-12-14T08:00:00Z",
        updated_at: "2026-12-14T08:00:00Z",
      },
    ]);
    vi.mocked(api.queue.position).mockResolvedValue({
      queue_entry: {
        id: "q1",
        visit_id: "v1",
        department_id: "dep1",
        queue_date: "2026-12-14",
        queue_number: 2,
        ticket_code: "CARDIO-002",
        status: "waiting",
        called_at: null,
        created_at: "2026-12-14T08:01:00Z",
        updated_at: "2026-12-14T08:01:00Z",
      },
      position_ahead: 1,
      estimated_wait_minutes: 12,
      wait_time_is_synthetic_estimate: true,
      wait_time_disclaimer: "Simulated queue wait estimate for demonstration only.",
    });
    vi.mocked(api.followUps.list).mockResolvedValue([]);
    vi.mocked(api.notifications.list).mockResolvedValue([
      {
        id: "n1",
        patient_id: "p1",
        follow_up_id: null,
        notification_type: "queue_update",
        message: "Queue ticket CARDIO-002 issued.",
        scheduled_at: "2026-12-14T08:01:00Z",
        delivery_status: "delivered",
        is_read: false,
        delivered_at: "2026-12-14T08:01:00Z",
        created_at: "2026-12-14T08:01:00Z",
        updated_at: "2026-12-14T08:01:00Z",
      },
    ]);

    render(
      <AuthProvider>
        <MemoryRouter>
          <PatientDashboardPage />
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Welcome back, Maya Sharma/i)).toBeInTheDocument();
      expect(screen.getByText(/^Ticket CARDIO-002$/i)).toBeInTheDocument();
      expect(screen.getByText(/~12 min/i)).toBeInTheDocument();
      expect(screen.getByText(/simulated demo estimate/i)).toBeInTheDocument();
      expect(screen.getByText(/Queue ticket CARDIO-002 issued/i)).toBeInTheDocument();
    });
  });

  it("renders AssistantChatPage multilingual options, RAG source citations, and DischargeInfoPage safety notice", async () => {
    vi.mocked(api.patients.me).mockResolvedValue({
      id: "p1",
      patient_code: "PAT-1",
      user_id: "u1",
      first_name: "Priya",
      last_name: "Rao",
      date_of_birth: null,
      phone: null,
      email: "priya@example.com",
      preferred_language: "kn",
      address: null,
      created_at: "2026-12-14T00:00:00Z",
      updated_at: "2026-12-14T00:00:00Z",
    });
    vi.mocked(api.journeys.current).mockRejectedValue(new Error("none"));
    vi.mocked(api.appointments.list).mockResolvedValue([]);
    vi.mocked(api.registrations.list).mockResolvedValue([]);
    vi.mocked(api.assistant.createOrResume).mockResolvedValue({
      id: "c1",
      user_id: "u1",
      patient_id: "p1",
      journey_id: null,
      language: "kn",
      status: "active",
      created_at: "2026-12-14T08:00:00Z",
      updated_at: "2026-12-14T08:00:00Z",
    });
    vi.mocked(api.assistant.messages).mockResolvedValue([]);
    vi.mocked(api.assistant.sendMessage).mockResolvedValue({
      conversation: {
        id: "c1",
        user_id: "u1",
        patient_id: "p1",
        journey_id: null,
        language: "kn",
        status: "active",
        created_at: "2026-12-14T08:00:00Z",
        updated_at: "2026-12-14T08:05:00Z",
      },
      user_message: {
        id: "m1",
        conversation_id: "c1",
        sender: "patient",
        content: "Where is Cardiology?",
        detected_language: "kn",
        intent: "hospital_faq",
        extracted_entities_json: {},
        tool_results_json: [],
        safety_flagged: false,
        created_at: "2026-12-14T08:05:00Z",
        action_proposal: null,
        citations: [],
      },
      assistant_message: {
        id: "m2",
        conversation_id: "c1",
        sender: "assistant",
        content: "Cardiology is on Floor 2 of Building A.",
        detected_language: "kn",
        intent: "hospital_faq",
        extracted_entities_json: {},
        tool_results_json: [],
        safety_flagged: false,
        created_at: "2026-12-14T08:05:01Z",
        action_proposal: null,
        citations: [
          {
            document_id: "d1",
            source_key: "04_department_locations.md",
            title: "Hospital Department Locations",
            category: "department_locations",
            section_heading: "Building A",
            chunk_index: 0,
            similarity_score: 0.72,
            snippet: "Floor 2: Cardiology Department",
          },
        ],
      },
    });

    render(
      <MemoryRouter>
        <AssistantChatPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByLabelText("Assistant language")).toHaveValue("kn");
    });

    const input = screen.getByLabelText("Message input");
    fireEvent.change(input, { target: { value: "Where is Cardiology?" } });
    fireEvent.click(screen.getByRole("button", { name: /Send/i }));

    await waitFor(() => {
      expect(screen.getByText(/Cardiology is on Floor 2/i)).toBeInTheDocument();
      expect(screen.getByText(/Verified Hospital Sources/i)).toBeInTheDocument();
      expect(screen.getByText(/Hospital Department Locations/i)).toBeInTheDocument();
    });

    cleanup();

    vi.mocked(api.visits.list).mockResolvedValue([
      {
        id: "v1",
        patient_id: "p1",
        appointment_id: null,
        journey_id: null,
        doctor_id: null,
        check_in_at: "2026-12-14T08:00:00Z",
        status: "discharged",
        created_at: "2026-12-14T08:00:00Z",
        updated_at: "2026-12-14T09:00:00Z",
      },
    ]);
    vi.mocked(api.discharge.localized).mockResolvedValue({
      discharge_id: "dis1",
      visit_id: "v1",
      approval_status: "approved",
      is_clinically_approved: true,
      source_language: "en",
      requested_language: "kn",
      translation_approved: false,
      instructions_text: "Take 10 mg daily.",
      clinical_notice: "No clinician-approved translation is available for this language.",
      discharged_at: "2026-12-14T09:00:00Z",
      approved_at: "2026-12-14T09:00:00Z",
    });

    render(
      <MemoryRouter>
        <DischargeInfoPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(
        screen.getByText(/No clinician-approved translation is available/i)
      ).toBeInTheDocument();
      expect(screen.getByText("Take 10 mg daily.")).toBeInTheDocument();
    });
  });
});
