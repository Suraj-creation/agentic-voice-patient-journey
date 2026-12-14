import type {
  AIChatTurnResponse,
  AIConversationRead,
  AIMessageRead,
  AIActionProposalRead,
  AppointmentRead,
  AppointmentStatus,
  AvailableSlotRead,
  DeliveryStatus,
  DepartmentRead,
  DischargeApprovalStatus,
  DischargeRead,
  DoctorAvailabilityRead,
  DoctorRead,
  FollowUpRead,
  FollowUpStatus,
  JourneyEventRead,
  JourneyHistoryEntry,
  JourneyStage,
  JourneyStatus,
  LocalizedDischargeRead,
  NotificationDispatchResponse,
  NotificationRead,
  NotificationType,
  PatientJourneyRead,
  PatientRead,
  QueueBoardItemRead,
  QueueEntryRead,
  QueuePositionRead,
  QueueStatus,
  RegistrationRead,
  TokenResponse,
  UserRead,
  VerificationStatus,
  VisitRead,
  VoiceSynthesizeResponse,
  VoiceTranscribeResponse,
  VoiceTurnResponse,
} from "@/types/api";
import type { HealthResponse } from "@/types/health";

const API_BASE = "/api/v1";
const TOKEN_KEY = "pja_access_token";

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = (await res.json()) as {
        detail?: string;
        title?: string;
        errors?: Array<{ msg?: string; loc?: unknown[] }>;
      };
      if (data.errors && data.errors.length > 0 && data.errors[0].msg) {
        detail = data.errors[0].msg;
      } else {
        detail = data.detail || data.title || detail;
      }
    } catch {
      // Ignore non-JSON error payloads
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  health: {
    check: () => request<HealthResponse>("/health"),
  },
  auth: {
    register: (payload: { email: string; password: string; full_name: string }) =>
      request<TokenResponse>("/auth/register", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    login: (email: string, password: string) =>
      request<TokenResponse>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      }),
    staffLogin: (email: string, password: string) =>
      request<TokenResponse>("/auth/staff/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      }),
    me: () => request<UserRead>("/auth/me"),
  },
  patients: {
    create: (payload: {
      first_name: string;
      last_name: string;
      date_of_birth?: string | null;
      phone?: string | null;
      email?: string | null;
      preferred_language?: string;
      address?: string | null;
    }) =>
      request<PatientRead>("/patients", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    me: () => request<PatientRead>("/patients/me"),
    updateMe: (payload: {
      first_name?: string;
      last_name?: string;
      date_of_birth?: string | null;
      phone?: string | null;
      email?: string | null;
      preferred_language?: string;
      address?: string | null;
    }) =>
      request<PatientRead>("/patients/me", {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    search: (q?: string) =>
      request<PatientRead[]>(`/patients/search${q ? `?q=${encodeURIComponent(q)}` : ""}`),
    getById: (patientId: string) => request<PatientRead>(`/patients/${patientId}`),
    updateById: (
      patientId: string,
      payload: {
        first_name?: string;
        last_name?: string;
        phone?: string | null;
        preferred_language?: string;
        address?: string | null;
      }
    ) =>
      request<PatientRead>(`/patients/${patientId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
  },
  departments: {
    list: () => request<DepartmentRead[]>("/departments"),
    create: (payload: {
      code: string;
      name: string;
      description?: string;
      floor_location?: string;
    }) =>
      request<DepartmentRead>("/departments", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
  },
  doctors: {
    list: (params?: { departmentId?: string; specialisation?: string }) => {
      const qs = new URLSearchParams();
      if (params?.departmentId) qs.set("department_id", params.departmentId);
      if (params?.specialisation) qs.set("specialisation", params.specialisation);
      const query = qs.toString();
      return request<DoctorRead[]>(`/doctors${query ? `?${query}` : ""}`);
    },
    availability: (doctorId: string) =>
      request<DoctorAvailabilityRead[]>(`/doctors/${doctorId}/availability`),
  },
  appointments: {
    slots: (params: { targetDate: string; doctorId?: string; departmentId?: string }) => {
      const qs = new URLSearchParams({ target_date: params.targetDate });
      if (params.doctorId) qs.set("doctor_id", params.doctorId);
      if (params.departmentId) qs.set("department_id", params.departmentId);
      return request<AvailableSlotRead[]>(`/appointments/slots?${qs.toString()}`);
    },
    list: (params?: {
      patientId?: string;
      doctorId?: string;
      status?: AppointmentStatus;
    }) => {
      const qs = new URLSearchParams();
      if (params?.patientId) qs.set("patient_id", params.patientId);
      if (params?.doctorId) qs.set("doctor_id", params.doctorId);
      if (params?.status) qs.set("status", params.status);
      const query = qs.toString();
      return request<AppointmentRead[]>(`/appointments${query ? `?${query}` : ""}`);
    },
    book: (payload: {
      patient_id?: string;
      doctor_id: string;
      journey_id?: string | null;
      scheduled_at: string;
      duration_minutes?: number;
      reason_for_visit?: string;
    }) =>
      request<AppointmentRead>("/appointments", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    cancel: (appointmentId: string) =>
      request<AppointmentRead>(`/appointments/${appointmentId}/cancel`, {
        method: "POST",
      }),
    reschedule: (
      appointmentId: string,
      payload: { new_scheduled_at: string; new_doctor_id?: string; reason_for_visit?: string }
    ) =>
      request<AppointmentRead>(`/appointments/${appointmentId}/reschedule`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
  },
  registrations: {
    submit: (payload: {
      patient_id?: string;
      journey_id?: string | null;
      submitted_info: Record<string, unknown>;
    }) =>
      request<RegistrationRead>("/registrations", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    list: (patientId?: string) =>
      request<RegistrationRead[]>(
        `/registrations${patientId ? `?patient_id=${patientId}` : ""}`
      ),
    verify: (
      registrationId: string,
      payload: { verification_status: VerificationStatus; rejection_reason?: string }
    ) =>
      request<RegistrationRead>(`/registrations/${registrationId}/verify`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
  },
  journeys: {
    create: (payload: { patient_id?: string; preferred_language?: string }) =>
      request<PatientJourneyRead>("/journeys", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    current: (patientId?: string) =>
      request<PatientJourneyRead>(
        `/journeys/current${patientId ? `?patient_id=${patientId}` : ""}`
      ),
    history: (patientId?: string) =>
      request<JourneyHistoryEntry[]>(
        `/journeys/history${patientId ? `?patient_id=${patientId}` : ""}`
      ),
    events: (journeyId: string) =>
      request<JourneyEventRead[]>(`/journeys/${journeyId}/events`),
    interrupt: (journeyId: string, reason: string) =>
      request<PatientJourneyRead>(`/journeys/${journeyId}/interrupt`, {
        method: "POST",
        body: JSON.stringify({ reason }),
      }),
    resume: (journeyId: string, notes?: string) =>
      request<PatientJourneyRead>(`/journeys/${journeyId}/resume`, {
        method: "POST",
        body: JSON.stringify({ notes }),
      }),
    complete: (journeyId: string, notes?: string) =>
      request<PatientJourneyRead>(`/journeys/${journeyId}/complete`, {
        method: "POST",
        body: JSON.stringify({ notes }),
      }),
    override: (
      journeyId: string,
      payload: {
        target_stage: JourneyStage;
        target_status?: JourneyStatus;
        reason: string;
      }
    ) =>
      request<PatientJourneyRead>(`/journeys/${journeyId}/override`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
  },
  visits: {
    checkIn: (payload: {
      patient_id?: string;
      appointment_id?: string | null;
      journey_id?: string | null;
      doctor_id?: string | null;
    }) =>
      request<VisitRead>("/visits/check-in", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    list: (patientId?: string) =>
      request<VisitRead[]>(`/visits${patientId ? `?patient_id=${patientId}` : ""}`),
  },
  queue: {
    createEntry: (payload: { visit_id: string; department_id: string; queue_date?: string }) =>
      request<QueueEntryRead>("/queue/entries", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    updateStatus: (queueId: string, status: QueueStatus) =>
      request<QueueEntryRead>(`/queue/entries/${queueId}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      }),
    position: (visitId: string) => request<QueuePositionRead>(`/queue/position/${visitId}`),
    callNext: (departmentId: string) =>
      request<QueueEntryRead>(`/queue/department/${departmentId}/call-next`, {
        method: "POST",
      }),
    departmentBoard: (departmentId: string) =>
      request<QueueBoardItemRead[]>(`/queue/department/${departmentId}`),
  },
  discharge: {
    list: () => request<DischargeRead[]>("/discharge"),
    create: (payload: { visit_id: string; approved_instructions: string }) =>
      request<DischargeRead>("/discharge", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    approve: (
      dischargeId: string,
      payload: {
        approval_status: DischargeApprovalStatus;
        approved_instructions?: string;
      }
    ) =>
      request<DischargeRead>(`/discharge/${dischargeId}/approve`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    byVisit: (visitId: string) => request<DischargeRead>(`/discharge/visit/${visitId}`),
    localized: (visitId: string, language = "en") =>
      request<LocalizedDischargeRead>(
        `/discharge/visit/${visitId}/localized?language=${encodeURIComponent(language)}`
      ),
  },
  followUps: {
    list: (patientId?: string) =>
      request<FollowUpRead[]>(`/follow-ups${patientId ? `?patient_id=${patientId}` : ""}`),
    schedule: (payload: {
      patient_id: string;
      visit_id: string;
      scheduled_date: string;
      notes?: string;
    }) =>
      request<FollowUpRead>("/follow-ups", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    updateStatus: (followupId: string, payload: { status: FollowUpStatus; notes?: string }) =>
      request<FollowUpRead>(`/follow-ups/${followupId}/status`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
  },
  notifications: {
    list: (patientId?: string) =>
      request<NotificationRead[]>(
        `/notifications${patientId ? `?patient_id=${patientId}` : ""}`
      ),
    create: (payload: {
      patient_id: string;
      follow_up_id?: string | null;
      notification_type: NotificationType;
      message: string;
      scheduled_at: string;
    }) =>
      request<NotificationRead>("/notifications", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    updateStatus: (notificationId: string, deliveryStatus: DeliveryStatus) =>
      request<NotificationRead>(`/notifications/${notificationId}/status`, {
        method: "PATCH",
        body: JSON.stringify({ delivery_status: deliveryStatus }),
      }),
    markRead: (notificationId: string) =>
      request<NotificationRead>(`/notifications/${notificationId}/read`, {
        method: "PATCH",
      }),
    dispatchDue: (includeFutureForDemo = false) =>
      request<NotificationDispatchResponse>(
        `/notifications/dispatch-due?include_future_for_demo=${includeFutureForDemo}`,
        { method: "POST" }
      ),
  },
  assistant: {
    createOrResume: (payload: { journey_id?: string | null; language?: string | null }) =>
      request<AIConversationRead>("/assistant/conversations", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    messages: (conversationId: string) =>
      request<AIMessageRead[]>(`/assistant/conversations/${conversationId}/messages`),
    sendMessage: (conversationId: string, payload: { content: string; language?: string }) =>
      request<AIChatTurnResponse>(`/assistant/conversations/${conversationId}/messages`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    interrupt: (conversationId: string) =>
      request<AIConversationRead>(`/assistant/conversations/${conversationId}/interrupt`, {
        method: "POST",
      }),
    confirmProposal: (proposalId: string) =>
      request<AIActionProposalRead>(`/assistant/proposals/${proposalId}/confirm`, {
        method: "POST",
      }),
    rejectProposal: (proposalId: string) =>
      request<AIActionProposalRead>(`/assistant/proposals/${proposalId}/reject`, {
        method: "POST",
      }),
    transcribeVoice: (payload: {
      audio_base64: string;
      mime_type: string;
      filename?: string;
      language?: string;
    }) =>
      request<VoiceTranscribeResponse>("/assistant/voice/transcribe", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    sendVoice: (
      conversationId: string,
      payload: {
        audio_base64: string;
        mime_type: string;
        filename?: string;
        language?: string;
        synthesize_audio?: boolean;
      }
    ) =>
      request<VoiceTurnResponse>(`/assistant/conversations/${conversationId}/voice`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    synthesizeVoice: (payload: { text: string; language?: string; voice?: string }) =>
      request<VoiceSynthesizeResponse>("/assistant/voice/synthesize", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
  },
};
