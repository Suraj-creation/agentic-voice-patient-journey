import type {
  AdminOverview,
  AgentTraceRead,
  AgentTraceSummary,
  AdminUserRead,
  AppointmentAdminRead,
  AuditRead,
  AvailabilityRead,
  AvailabilityWindow,
  CareQueue,
  CareTaskCreate,
  CareTaskPatientRead,
  CareTaskStaffRead,
  CareTaskStatus,
  CareTaskUpdate,
  DepartmentAdminRead,
  DepartmentInput,
  DoctorAdminRead,
  DoctorCreateInput,
  DoctorUpdateInput,
  InvoiceItem,
  InvoicePatientRead,
  InvoiceStaffRead,
  InvoiceStatus,
  KnowledgeDocumentContent,
  KnowledgeTopicInfo,
  LabOrderPatientRead,
  LabOrderStaffRead,
  LabOrderStatus,
  LabResultInput,
  MessageVisibility,
  PatientAdminRead,
  PaymentMethod,
  PrescriptionItem,
  PrescriptionPatientRead,
  PrescriptionStaffRead,
  PrescriptionStatus,
  StaffUserCreateInput,
  StaffUserCreated,
  SystemInfo,
  UnreadMessage,
  UserRole,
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
  RealtimeSessionRead,
  VoiceConsentRead,
} from "@/types/api";
import type { HealthResponse } from "@/types/health";
import type { HospitalMap, MapSlot } from "@/types/hospitalMap";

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

export type DocumentKind = "lab" | "prescription" | "invoice" | "appointment";

/** Fetch a PDF with the bearer header (never a token in the URL) and save it via a temporary link. */
async function downloadDocument(kind: DocumentKind, id: string): Promise<void> {
  const token = getStoredToken();
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(`${API_BASE}/documents/${kind}/${encodeURIComponent(id)}.pdf`, { headers });
  if (!res.ok) throw new ApiError(res.status, `Could not download the document (${res.status})`);
  const blob = await res.blob();
  if (blob.type.split(";")[0] !== "application/pdf" || blob.size === 0) {
    throw new Error("The server did not return a PDF. Please try again.");
  }
  const match = /filename="?([^";]+)"?/.exec(res.headers.get("Content-Disposition") ?? "");
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = match?.[1] ?? `${kind}.pdf`;
  document.body.appendChild(a);
  try {
    a.click();
  } finally {
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

export const api = {
  hospitalMap: {
    get: () => request<HospitalMap>("/hospital-map"),
    slots: (doctorId: string, targetDate: string, signal?: AbortSignal) => {
      const params = new URLSearchParams({ doctor_id: doctorId, target_date: targetDate });
      return request<MapSlot[]>(`/hospital-map/slots?${params}`, { signal, cache: "no-store" });
    },
  },
  documents: { download: downloadDocument },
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
    voiceConsent: () => request<VoiceConsentRead>("/assistant/voice/consent"),
    updateVoiceConsent: (noticeId: string, granted: boolean) =>
      request<VoiceConsentRead>("/assistant/voice/consent", {
        method: "PUT",
        body: JSON.stringify({ notice_id: noticeId, granted }),
      }),
    createOrResume: (payload: { journey_id?: string | null; language?: string | null }) =>
      request<AIConversationRead>("/assistant/conversations", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    messages: (conversationId: string) =>
      request<AIMessageRead[]>(`/assistant/conversations/${conversationId}/messages`),
    sendMessage: (conversationId: string, payload: { content: string; channel?: "text" | "voice" }) =>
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
    realtimeSession: (conversationId: string) =>
      request<RealtimeSessionRead>("/assistant/voice/realtime-session", {
        method: "POST",
        body: JSON.stringify({ conversation_id: conversationId }),
      }),

  },

  care: {
    createTask: (payload: CareTaskCreate) =>
      request<CareTaskPatientRead | CareTaskStaffRead>("/care/tasks", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    myTasks: () => request<CareTaskPatientRead[]>("/care/tasks/mine"),
    unread: () => request<UnreadMessage[]>("/care/unread"),
    /** Patients get patient-visible messages only; staff get the full thread. */
    getPatientTask: (taskId: string) => request<CareTaskPatientRead>(`/care/tasks/${taskId}`),
    getStaffTask: (taskId: string) => request<CareTaskStaffRead>(`/care/tasks/${taskId}`),
    patientReply: (taskId: string, body: string) =>
      request<CareTaskPatientRead>(`/care/tasks/${taskId}/messages`, {
        method: "POST",
        body: JSON.stringify({ body }),
      }),
    staffReply: (taskId: string, body: string, visibility: MessageVisibility) =>
      request<CareTaskStaffRead>(`/care/tasks/${taskId}/messages`, {
        method: "POST",
        body: JSON.stringify({ body, visibility }),
      }),
    cancel: (taskId: string) =>
      request<CareTaskPatientRead>(`/care/tasks/${taskId}/cancel`, { method: "POST" }),
    markRead: (taskId: string) =>
      request<{ marked: number }>(`/care/tasks/${taskId}/read`, { method: "POST" }),
    update: (taskId: string, payload: CareTaskUpdate) =>
      request<CareTaskStaffRead>(`/care/tasks/${taskId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    inbox: (params?: { queue?: CareQueue; status?: CareTaskStatus; limit?: number }) => {
      const qs = new URLSearchParams();
      if (params?.queue) qs.set("queue", params.queue);
      if (params?.status) qs.set("status", params.status);
      if (params?.limit) qs.set("limit", String(params.limit));
      const q = qs.toString();
      return request<CareTaskStaffRead[]>(`/care/inbox${q ? `?${q}` : ""}`);
    },
  },
  lab: {
    mine: () => request<LabOrderPatientRead[]>("/lab/orders/mine"),
    list: (params?: { patientId?: string; status?: LabOrderStatus }) => {
      const qs = new URLSearchParams();
      if (params?.patientId) qs.set("patient_id", params.patientId);
      if (params?.status) qs.set("status", params.status);
      const q = qs.toString();
      return request<LabOrderStaffRead[]>(`/lab/orders${q ? `?${q}` : ""}`);
    },
    create: (payload: {
      patient_id: string;
      test_name: string;
      prep_instructions?: string | null;
      scheduled_at?: string | null;
      ordering_doctor_id?: string | null;
      note?: string | null;
    }) =>
      request<LabOrderStaffRead>("/lab/orders", { method: "POST", body: JSON.stringify(payload) }),
    update: (
      orderId: string,
      payload: {
        status?: LabOrderStatus;
        scheduled_at?: string | null;
        prep_instructions?: string | null;
        note?: string | null;
      }
    ) =>
      request<LabOrderStaffRead>(`/lab/orders/${orderId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    addResults: (orderId: string, results: LabResultInput[]) =>
      request<LabOrderStaffRead>(`/lab/orders/${orderId}/results`, {
        method: "POST",
        body: JSON.stringify({ results }),
      }),
    release: (orderId: string) =>
      request<LabOrderStaffRead>(`/lab/orders/${orderId}/release`, { method: "POST" }),
  },
  pharmacy: {
    mine: () => request<PrescriptionPatientRead[]>("/prescriptions/mine"),
    requestRefill: (prescriptionId: string, message?: string) =>
      request<CareTaskPatientRead>(`/prescriptions/${prescriptionId}/refill`, {
        method: "POST",
        body: JSON.stringify(message ? { message } : {}),
      }),
    list: (params?: { patientId?: string; status?: PrescriptionStatus }) => {
      const qs = new URLSearchParams();
      if (params?.patientId) qs.set("patient_id", params.patientId);
      if (params?.status) qs.set("status", params.status);
      const q = qs.toString();
      return request<PrescriptionStaffRead[]>(`/prescriptions${q ? `?${q}` : ""}`);
    },
    create: (payload: { patient_id: string; items: PrescriptionItem[] }) =>
      request<PrescriptionStaffRead>("/prescriptions", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    update: (
      prescriptionId: string,
      payload: { status?: PrescriptionStatus; pharmacy_note?: string | null; quote_total?: number | null }
    ) =>
      request<PrescriptionStaffRead>(`/prescriptions/${prescriptionId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
  },
  billing: {
    mine: () => request<InvoicePatientRead[]>("/billing/invoices/mine"),
    list: (params?: { patientId?: string; status?: InvoiceStatus }) => {
      const qs = new URLSearchParams();
      if (params?.patientId) qs.set("patient_id", params.patientId);
      if (params?.status) qs.set("status", params.status);
      const q = qs.toString();
      return request<InvoiceStaffRead[]>(`/billing/invoices${q ? `?${q}` : ""}`);
    },
    create: (payload: {
      patient_id: string;
      items: InvoiceItem[];
      insurance_covered?: number;
      due_date?: string | null;
      note?: string | null;
    }) =>
      request<InvoiceStaffRead>("/billing/invoices", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    recordPayment: (
      invoiceId: string,
      payload: { amount: number; method: PaymentMethod; reference?: string | null }
    ) =>
      request<InvoiceStaffRead>(`/billing/invoices/${invoiceId}/payments`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    waive: (invoiceId: string) =>
      request<InvoiceStaffRead>(`/billing/invoices/${invoiceId}/waive`, { method: "POST" }),
  },
  admin: {
    overview: () => request<AdminOverview>("/admin/overview"),
    departments: {
      list: () => request<DepartmentAdminRead[]>("/admin/departments"),
      create: (payload: DepartmentInput) =>
        request<DepartmentAdminRead>("/admin/departments", {
          method: "POST",
          body: JSON.stringify(payload),
        }),
      update: (id: string, payload: Partial<Omit<DepartmentInput, "code">>) =>
        request<DepartmentAdminRead>(`/admin/departments/${id}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        }),
      remove: (id: string) => request<void>(`/admin/departments/${id}`, { method: "DELETE" }),
    },
    doctors: {
      list: (params?: { q?: string; departmentId?: string; isActive?: boolean }) => {
        const qs = new URLSearchParams();
        if (params?.q) qs.set("q", params.q);
        if (params?.departmentId) qs.set("department_id", params.departmentId);
        if (params?.isActive !== undefined) qs.set("is_active", String(params.isActive));
        const q = qs.toString();
        return request<DoctorAdminRead[]>(`/admin/doctors${q ? `?${q}` : ""}`);
      },
      create: (payload: DoctorCreateInput) =>
        request<DoctorAdminRead>("/admin/doctors", {
          method: "POST",
          body: JSON.stringify(payload),
        }),
      update: (id: string, payload: DoctorUpdateInput) =>
        request<DoctorAdminRead>(`/admin/doctors/${id}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        }),
      availability: (id: string) => request<AvailabilityRead[]>(`/admin/doctors/${id}/availability`),
      /** Replaces the whole weekly list; the body is a bare JSON array. */
      replaceAvailability: (id: string, windows: AvailabilityWindow[]) =>
        request<AvailabilityRead[]>(`/admin/doctors/${id}/availability`, {
          method: "PUT",
          body: JSON.stringify(windows),
        }),
    },
    patients: (q?: string, limit = 50) => {
      const qs = new URLSearchParams({ limit: String(limit) });
      if (q) qs.set("q", q);
      return request<PatientAdminRead[]>(`/admin/patients?${qs.toString()}`);
    },
    appointments: (params?: { date?: string; status?: string; doctorId?: string }) => {
      const qs = new URLSearchParams();
      if (params?.date) qs.set("date", params.date);
      if (params?.status) qs.set("status", params.status);
      if (params?.doctorId) qs.set("doctor_id", params.doctorId);
      const q = qs.toString();
      return request<AppointmentAdminRead[]>(`/admin/appointments${q ? `?${q}` : ""}`);
    },
    users: {
      list: (params?: { q?: string; role?: UserRole; includePatients?: boolean }) => {
        const qs = new URLSearchParams();
        if (params?.q) qs.set("q", params.q);
        if (params?.role) qs.set("role", params.role);
        if (params?.includePatients) qs.set("include_patients", "true");
        const q = qs.toString();
        return request<AdminUserRead[]>(`/admin/users${q ? `?${q}` : ""}`);
      },
      /** The response carries the temporary password once; it is never retrievable again. */
      create: (payload: StaffUserCreateInput) =>
        request<StaffUserCreated>("/admin/users", { method: "POST", body: JSON.stringify(payload) }),
      update: (id: string, payload: { role?: UserRole; is_active?: boolean }) =>
        request<AdminUserRead>(`/admin/users/${id}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        }),
    },
    audit: (params?: { limit?: number; entity?: string; action?: string }) => {
      const qs = new URLSearchParams();
      if (params?.limit) qs.set("limit", String(params.limit));
      if (params?.entity) qs.set("entity", params.entity);
      if (params?.action) qs.set("action", params.action);
      const q = qs.toString();
      return request<AuditRead[]>(`/admin/audit${q ? `?${q}` : ""}`);
    },
    traces: (params?: { limit?: number; intent?: string; outcome?: string; failed_only?: boolean }) => {
      const qs = new URLSearchParams();
      if (params?.limit) qs.set("limit", String(params.limit));
      if (params?.intent) qs.set("intent", params.intent);
      if (params?.outcome) qs.set("outcome", params.outcome);
      if (params?.failed_only) qs.set("failed_only", "true");
      const q = qs.toString();
      return request<AgentTraceRead[]>(`/admin/traces${q ? `?${q}` : ""}`);
    },
    tracesSummary: () => request<AgentTraceSummary>("/admin/traces/summary"),
    system: () => request<SystemInfo>("/admin/system"),
    knowledge: {
      topics: () => request<KnowledgeTopicInfo[]>("/admin/knowledge/topics"),
      get: (topic: string, filename: string) =>
        request<KnowledgeDocumentContent>(
          `/admin/knowledge/${encodeURIComponent(topic)}/${encodeURIComponent(filename)}`
        ),
      save: (topic: string, filename: string, markdown: string) =>
        request<KnowledgeDocumentContent>(
          `/admin/knowledge/${encodeURIComponent(topic)}/${encodeURIComponent(filename)}`,
          { method: "PUT", body: JSON.stringify({ markdown }) }
        ),
      remove: (topic: string, filename: string) =>
        request<void>(
          `/admin/knowledge/${encodeURIComponent(topic)}/${encodeURIComponent(filename)}`,
          { method: "DELETE" }
        ),
    },
  },
};
