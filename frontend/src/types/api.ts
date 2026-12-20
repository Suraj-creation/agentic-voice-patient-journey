export type UserRole =
  | "patient"
  | "receptionist"
  | "nurse"
  | "doctor"
  | "admin"
  | "pharmacist"
  | "lab_technician"
  | "billing";

export const STAFF_ROLES: UserRole[] = [
  "receptionist",
  "nurse",
  "doctor",
  "admin",
  "pharmacist",
  "lab_technician",
  "billing",
];

export interface UserRead {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: UserRead;
}

export interface PatientRead {
  id: string;
  patient_code: string;
  user_id: string | null;
  first_name: string;
  last_name: string;
  date_of_birth: string | null;
  phone: string | null;
  email: string | null;
  preferred_language: string;
  address: string | null;
  created_at: string;
  updated_at: string;
}

export interface DepartmentRead {
  id: string;
  code: string;
  name: string;
  description: string | null;
  floor_location: string | null;
  is_active: boolean;
  location?: string | null;
  symptom_keywords?: string[] | null;
  created_at: string;
  updated_at: string;
}

export interface DoctorRead {
  id: string;
  doctor_code: string;
  user_id: string | null;
  department_id: string;
  full_name: string;
  specialisation: string;
  is_active: boolean;
  // Optional profile fields (added in phase 11; absent from older API responses).
  qualifications?: string | null;
  bio?: string | null;
  years_experience?: number | null;
  languages?: string[] | null;
  conditions_treated?: string[] | null;
  consultation_modes?: string[] | null;
  consultation_fee?: number | null;
  room?: string | null;
  created_at: string;
  updated_at: string;
}

export interface DoctorAvailabilityRead {
  id: string;
  doctor_id: string;
  day_of_week: number;
  start_time: string;
  end_time: string;
  slot_duration_minutes: number;
  is_available: boolean;
  created_at: string;
  updated_at: string;
}

export interface AvailableSlotRead {
  doctor_id: string;
  doctor_name: string;
  department_id: string;
  scheduled_at: string;
  duration_minutes: number;
}

export type AppointmentStatus =
  | "pending"
  | "confirmed"
  | "checked_in"
  | "completed"
  | "cancelled"
  | "no_show";

export interface AppointmentRead {
  id: string;
  patient_id: string;
  doctor_id: string;
  journey_id: string | null;
  scheduled_at: string;
  duration_minutes: number;
  status: AppointmentStatus;
  reason_for_visit: string | null;
  created_at: string;
  updated_at: string;
}

export type VerificationStatus = "pending" | "verified" | "rejected";

export interface RegistrationRead {
  id: string;
  patient_id: string;
  journey_id: string | null;
  submitted_info: Record<string, unknown>;
  verification_status: VerificationStatus;
  verified_by_staff_id: string | null;
  verified_at: string | null;
  rejection_reason: string | null;
  created_at: string;
  updated_at: string;
}

export type JourneyStage =
  | "ENQUIRY"
  | "APPOINTMENT"
  | "REGISTRATION"
  | "VISIT"
  | "DISCHARGE"
  | "FOLLOW_UP"
  | "COMPLETED";

export type JourneyStatus = "active" | "interrupted" | "on_hold" | "completed" | "cancelled";

export type JourneyTriggerSource =
  | "patient_action"
  | "staff_action"
  | "staff_override"
  | "system";

export interface PatientJourneyRead {
  id: string;
  patient_id: string;
  current_stage: JourneyStage;
  status: JourneyStatus;
  preferred_language: string;
  interruption_reason: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface JourneyEventRead {
  id: string;
  journey_id: string;
  from_stage: JourneyStage | null;
  to_stage: JourneyStage;
  from_status: JourneyStatus | null;
  to_status: JourneyStatus;
  event_type: string;
  trigger_source: JourneyTriggerSource;
  actor_user_id: string | null;
  actor_role: string | null;
  notes: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface JourneyHistoryEntry {
  journey: PatientJourneyRead;
  events: JourneyEventRead[];
}

export type VisitStatus =
  | "checked_in"
  | "waiting"
  | "in_consultation"
  | "discharged"
  | "cancelled";

export interface VisitRead {
  id: string;
  patient_id: string;
  appointment_id: string | null;
  journey_id: string | null;
  doctor_id: string | null;
  check_in_at: string;
  status: VisitStatus;
  created_at: string;
  updated_at: string;
}

export type QueueStatus = "waiting" | "called" | "serving" | "completed" | "skipped";

export interface QueueEntryRead {
  id: string;
  visit_id: string;
  department_id: string;
  queue_date: string;
  queue_number: number;
  ticket_code: string;
  status: QueueStatus;
  called_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface QueuePositionRead {
  queue_entry: QueueEntryRead;
  position_ahead: number;
  estimated_wait_minutes: number;
  wait_time_is_synthetic_estimate: boolean;
  wait_time_disclaimer: string;
}

export interface QueueBoardItemRead {
  queue_id: string;
  ticket_code: string;
  queue_number: number;
  department_id: string;
  status: QueueStatus;
  called_at: string | null;
  position_ahead: number;
  estimated_wait_minutes: number;
  wait_time_is_synthetic_estimate: boolean;
  wait_time_disclaimer: string;
  is_mine: boolean;
  visit_id: string | null;
}

export type DischargeApprovalStatus = "draft" | "approved" | "rejected";

export interface DischargeRead {
  id: string;
  visit_id: string;
  discharged_at: string | null;
  approved_instructions: string;
  source_language: string;
  approved_translations_json: Record<string, string>;
  approval_status: DischargeApprovalStatus;
  approved_by_staff_id: string | null;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface LocalizedDischargeRead {
  discharge_id: string;
  visit_id: string;
  approval_status: DischargeApprovalStatus;
  is_clinically_approved: boolean;
  source_language: string;
  requested_language: string;
  translation_approved: boolean;
  instructions_text: string;
  clinical_notice: string | null;
  discharged_at: string | null;
  approved_at: string | null;
}

export type FollowUpStatus = "scheduled" | "completed" | "missed" | "cancelled";

export interface FollowUpRead {
  id: string;
  patient_id: string;
  visit_id: string;
  scheduled_date: string;
  status: FollowUpStatus;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export type NotificationType =
  | "appointment_confirmation"
  | "appointment_reminder"
  | "registration_update"
  | "queue_update"
  | "discharge_summary"
  | "follow_up_reminder"
  | "general";

export type DeliveryStatus = "pending" | "sent" | "delivered" | "failed" | "cancelled";

export interface NotificationRead {
  id: string;
  patient_id: string;
  follow_up_id: string | null;
  notification_type: NotificationType;
  message: string;
  scheduled_at: string;
  delivery_status: DeliveryStatus;
  is_read: boolean;
  delivered_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface NotificationDispatchResponse {
  dispatched_count: number;
  notification_ids: string[];
}

export type ProposalStatus =
  | "pending"
  | "confirmed"
  | "rejected"
  | "executed"
  | "failed"
  | "expired";

export interface AIActionProposalRead {
  id: string;
  conversation_id: string;
  message_id: string;
  journey_id: string | null;
  action_type:
    | "BOOK_APPOINTMENT"
    | "CANCEL_APPOINTMENT"
    | "RESCHEDULE_APPOINTMENT"
    | "SUBMIT_REGISTRATION"
    | "CHECK_IN_VISIT"
    | "UPDATE_PATIENT_PROFILE";
  summary: string;
  payload_json: Record<string, unknown>;
  status: ProposalStatus;
  execution_result_json: Record<string, unknown>;
  expires_at: string;
  created_at: string;
}

export interface AIConversationRead {
  id: string;
  user_id: string;
  patient_id: string;
  journey_id: string | null;
  language: string;
  status: "active" | "interrupted" | "closed";
  created_at: string;
  updated_at: string;
}

export interface SourceCitationRead {
  document_id: string;
  source_key: string;
  title: string;
  category: string;
  section_heading: string | null;
  chunk_index: number;
  similarity_score: number;
  snippet: string;
}

export type WorkflowEventType =
  | "intent_identified"
  | "tool_execution_completed"
  | "tool_execution_failed"
  | "confirmation_required"
  | "booking_confirmed"
  | "action_completed"
  | "human_escalation_required"
  | "agent_error";

export type WorkflowEventStatus = "done" | "waiting" | "failed";

export interface WorkflowEvent {
  type: WorkflowEventType;
  label: string;
  status: WorkflowEventStatus;
}

/** A slot the assistant offered this turn; label is hospital time, exactly as in the reply. */
export interface OfferedSlot {
  doctor_id: string;
  doctor_name: string;
  scheduled_at: string;
  label: string;
}

export interface AIMessageRead {
  id: string;
  conversation_id: string;
  sender: "patient" | "assistant" | "system";
  content: string;
  detected_language: string;
  intent: string | null;
  extracted_entities_json: Record<string, unknown>;
  tool_results_json: Array<Record<string, unknown>>;
  safety_flagged: boolean;
  created_at: string;
  action_proposal: AIActionProposalRead | null;
  citations: SourceCitationRead[];
  workflow_events?: WorkflowEvent[];
  offered_slots?: OfferedSlot[];
}

export interface AIChatTurnResponse {
  conversation: AIConversationRead;
  user_message: AIMessageRead;
  assistant_message: AIMessageRead;
}

export interface VoiceConsentRead {
  notice_id: string;
  notice: string;
  granted: boolean;
}

export interface RealtimeSessionRead {
  client_secret: string;
  expires_at: string | number;
  webrtc_url: string;
  model: string;
}

// ---------------------------------------------------------------------------
// Phase 11: care coordination, lab, pharmacy, billing (mirrors backend schemas)
// ---------------------------------------------------------------------------

export type CareQueue = "doctor" | "nursing" | "pharmacy" | "lab" | "billing" | "front_desk";
export type CareTaskKind =
  | "question"
  | "consult"
  | "callback"
  | "refill"
  | "report_request"
  | "billing_query"
  | "outbound";
export type CareTaskStatus =
  | "open"
  | "in_progress"
  | "waiting_patient"
  | "scheduled"
  | "resolved"
  | "declined"
  | "cancelled"
  | "escalated";
export type CareTaskPriority = "routine" | "soon" | "urgent";
export type ConsultMode = "video" | "phone" | "in_person";
export type MessageVisibility = "patient" | "internal";

export interface CareTaskCreate {
  patient_id?: string | null;
  queue?: CareQueue | null;
  kind: CareTaskKind;
  subject: string;
  message: string;
  assigned_doctor_id?: string | null;
  consult_mode?: ConsultMode | null;
  preferred_time?: string | null;
  priority?: CareTaskPriority;
  related_id?: string | null;
}

export interface CareMessagePatientRead {
  id: string;
  author_role: string;
  author_name: string | null;
  body: string;
  created_at: string;
  read_by_patient_at: string | null;
}

export interface CareMessageStaffRead extends CareMessagePatientRead {
  visibility: MessageVisibility;
}

export interface CareTaskPatientRead {
  id: string;
  queue: CareQueue;
  kind: CareTaskKind;
  subject: string;
  status: CareTaskStatus;
  priority: CareTaskPriority;
  assigned_doctor_id: string | null;
  assigned_doctor_name: string | null;
  consult_mode: ConsultMode | null;
  preferred_time: string | null;
  scheduled_at: string | null;
  meeting_url: string | null;
  created_at: string;
  updated_at: string;
  messages: CareMessagePatientRead[];
  unread_count: number;
}

export interface CareTaskStaffRead {
  id: string;
  patient_id: string;
  patient_name: string;
  patient_code: string;
  queue: CareQueue;
  kind: CareTaskKind;
  subject: string;
  status: CareTaskStatus;
  priority: CareTaskPriority;
  assigned_doctor_id: string | null;
  assigned_doctor_name: string | null;
  assigned_user_id: string | null;
  consult_mode: ConsultMode | null;
  preferred_time: string | null;
  scheduled_at: string | null;
  meeting_url: string | null;
  escalate_after: string;
  related_id: string | null;
  created_at: string;
  updated_at: string;
  messages: CareMessageStaffRead[];
}

export interface CareTaskUpdate {
  status?: CareTaskStatus;
  scheduled_at?: string | null;
  assigned_user_id?: string | null;
  priority?: CareTaskPriority;
  meeting_url?: string | null;
}

export interface UnreadMessage {
  task_id: string;
  task_subject: string;
  message_id: string;
  author_role: string;
  author_name: string | null;
  body: string;
  created_at: string;
}

export type LabOrderStatus = "ordered" | "scheduled" | "sample_collected" | "resulted" | "released";

export interface LabResultRead {
  id: string;
  analyte: string;
  value: string;
  unit: string | null;
  reference_range: string | null;
  flag: string | null;
  released_at: string | null;
}

export interface LabResultInput {
  analyte: string;
  value: string;
  unit?: string | null;
  reference_range?: string | null;
  flag?: string | null;
}

export interface LabOrderPatientRead {
  id: string;
  test_name: string;
  status: LabOrderStatus;
  ordering_doctor_name: string | null;
  prep_instructions: string | null;
  scheduled_at: string | null;
  released_at: string | null;
  results: LabResultRead[];
}

export interface LabOrderStaffRead {
  id: string;
  patient_id: string;
  patient_name: string;
  ordering_doctor_id: string | null;
  ordering_doctor_name: string | null;
  test_name: string;
  prep_instructions: string | null;
  status: LabOrderStatus;
  scheduled_at: string | null;
  note: string | null;
  created_at: string;
  results: LabResultRead[];
}

export type PrescriptionStatus = "issued" | "sent_to_pharmacy" | "ready" | "dispensed" | "cancelled";

export interface PrescriptionItem {
  drug: string;
  strength?: string | null;
  form?: string | null;
  dose?: string | null;
  frequency?: string | null;
  duration?: string | null;
  quantity?: number | null;
}

export interface PrescriptionPatientRead {
  id: string;
  doctor_name: string | null;
  issued_at: string;
  status: PrescriptionStatus;
  items: PrescriptionItem[];
  pharmacy_note: string | null;
  quote_total: number | null;
}

export interface PrescriptionStaffRead extends PrescriptionPatientRead {
  patient_id: string;
  patient_name: string;
  doctor_id: string | null;
}

export type InvoiceStatus = "unpaid" | "partially_paid" | "paid" | "waived";
export type PaymentMethod = "counter_cash" | "counter_card" | "upi_at_counter" | "insurance";

export interface InvoiceItem {
  description: string;
  amount: number;
}

export interface PaymentRead {
  id: string;
  amount: number;
  method: PaymentMethod;
  reference: string | null;
  recorded_at: string;
}

export interface InvoicePatientRead {
  id: string;
  visit_id: string | null;
  appointment_id: string | null;
  items: InvoiceItem[];
  total: number;
  insurance_covered: number;
  patient_due: number;
  status: InvoiceStatus;
  due_date: string | null;
  created_at: string;
  payments: PaymentRead[];
}

export interface InvoiceStaffRead extends InvoicePatientRead {
  patient_id: string;
  patient_name: string;
  note: string | null;
}

// ---------------------------------------------------------------------------
// Phase 11: admin console
// ---------------------------------------------------------------------------

export interface DayCount {
  date: string;
  count: number;
}

export interface NamedCount {
  name: string;
  count: number;
}

export interface AdminOverview {
  counts: {
    patients: number;
    doctors: number;
    active_doctors: number;
    departments: number;
    staff_users: number;
    appointments_total: number;
  };
  appointments_today: number;
  appointments_per_day: DayCount[];
  appointments_by_department: NamedCount[];
  registrations_by_status: Record<string, number>;
  open_care_tasks_by_queue: Record<string, number>;
  escalated_tasks: number;
  unpaid_invoice_total: number;
  lab_results_awaiting_release: number;
}

export interface DepartmentInput {
  code: string;
  name: string;
  description?: string | null;
  floor_location?: string | null;
  is_active?: boolean;
  symptom_keywords?: string[];
  is_opd?: boolean;
}

export interface DepartmentAdminRead extends DepartmentRead {
  is_opd: boolean;
}

export interface DoctorAdminRead extends DoctorRead {
  department_name: string | null;
}

export interface DoctorCreateInput {
  doctor_code: string;
  user_id?: string | null;
  department_id: string;
  full_name: string;
  specialisation: string;
  is_active?: boolean;
  qualifications?: string | null;
  bio?: string | null;
  years_experience?: number | null;
  languages?: string[];
  conditions_treated?: string[];
  consultation_modes?: string[];
  consultation_fee?: number | null;
  room?: string | null;
}

export type DoctorUpdateInput = Partial<Omit<DoctorCreateInput, "doctor_code">>;

export interface AvailabilityWindow {
  day_of_week: number;
  /** "HH:MM" or "HH:MM:SS" */
  start_time: string;
  end_time: string;
  slot_duration_minutes: number;
  is_available: boolean;
}

export interface AvailabilityRead extends AvailabilityWindow {
  id: string;
}

export interface PatientAdminRead {
  id: string;
  patient_code: string;
  first_name: string;
  last_name: string;
  email: string | null;
  phone: string | null;
  date_of_birth: string | null;
  user_id: string | null;
  created_at: string;
}

export interface AppointmentAdminRead {
  id: string;
  scheduled_at: string;
  duration_minutes: number;
  status: string;
  reason_for_visit: string | null;
  patient_id: string;
  patient_name: string;
  patient_code: string;
  doctor_id: string;
  doctor_name: string;
  department_name: string;
}

export interface AdminUserRead {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
}

export interface StaffUserCreateInput {
  email: string;
  full_name: string;
  role: UserRole;
  doctor_id?: string | null;
}

export interface StaffUserCreated {
  user: AdminUserRead;
  temporary_password: string;
}

export interface AuditRead {
  id: string;
  actor_user_id: string | null;
  actor_email: string | null;
  action: string;
  entity: string;
  entity_id: string | null;
  summary: string;
  created_at: string;
}

export interface SystemInfo {
  database_dialect: string;
  schema_version: string | null;
  table_row_counts: Record<string, number>;
  knowledge_document_count: number;
}

export interface KnowledgeDocInfo {
  filename: string;
  title: string;
  updated_at: string;
  chars: number;
}

export interface KnowledgeTopicInfo {
  topic: string;
  title: string;
  documents: KnowledgeDocInfo[];
}

export interface KnowledgeDocumentContent extends KnowledgeDocInfo {
  topic: string;
  markdown: string;
}

export interface ToolOutcome {
  tool: string;
  elapsed_ms?: number | null;
  section?: number | null;
  source_count?: number | null;
  top_similarity?: number | null;
  success: boolean;
  error_code: string | null;
}

export interface AgentTraceRead {
  id: string;
  created_at: string;
  patient_id: string | null;
  patient_name: string | null;
  patient_code: string | null;
  conversation_id: string | null;
  channel: "text" | "voice";
  language: string | null;
  intent: string | null;
  flow_type: string | null;
  flow_step: string | null;
  tools: ToolOutcome[];
  tool_count: number;
  failed_tool_count: number;
  latency_ms: number;
  outcome: string;
  safety_flagged: boolean;
}

export interface AgentTraceSummary {
  window_hours: number;
  turns: number;
  voice_share: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  tool_failure_rate: number;
  by_intent: Record<string, number>;
  by_outcome: Record<string, number>;
}
