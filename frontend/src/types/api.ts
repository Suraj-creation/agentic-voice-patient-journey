export type UserRole = "patient" | "receptionist" | "nurse" | "doctor" | "admin";

export const STAFF_ROLES: UserRole[] = ["receptionist", "nurse", "doctor", "admin"];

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
}

export interface AIChatTurnResponse {
  conversation: AIConversationRead;
  user_message: AIMessageRead;
  assistant_message: AIMessageRead;
  activity_status?: string[];
}

export interface VoiceTranscribeResponse {
  transcript: string;
  detected_language: string;
  confidence: number;
  needs_clarification: boolean;
  provider_name: string;
}

export interface VoiceSynthesizeResponse {
  audio_base64: string;
  content_type: string;
  language: string;
  provider_name: string;
  duration_estimate_ms: number | null;
}

export interface VoiceTurnResponse {
  transcription: VoiceTranscribeResponse;
  voice_clarification_required: boolean;
  clarification_message: string | null;
  turn: AIChatTurnResponse | null;
  assistant_audio?: VoiceSynthesizeResponse | null;
}
