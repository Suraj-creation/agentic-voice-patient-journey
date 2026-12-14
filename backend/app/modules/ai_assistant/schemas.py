from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.ai_assistant.models import (
    ConversationStatus,
    MessageSender,
    ProposalActionType,
    ProposalStatus,
)
from app.modules.rag.schemas import SourceCitation


class ConversationCreateRequest(BaseModel):
    journey_id: UUID | None = None
    language: str | None = Field(default=None, min_length=2, max_length=10)


class ConversationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    patient_id: UUID
    journey_id: UUID | None
    language: str
    status: ConversationStatus
    created_at: datetime
    updated_at: datetime


class ChatMessageCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    language: str | None = Field(default=None, min_length=2, max_length=10)


class ActionProposalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    message_id: UUID
    journey_id: UUID | None
    action_type: ProposalActionType
    summary: str
    payload_json: dict[str, Any]
    status: ProposalStatus
    execution_result_json: dict[str, Any]
    expires_at: datetime
    created_at: datetime


class ChatMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    sender: MessageSender
    content: str
    detected_language: str
    intent: str | None
    extracted_entities_json: dict[str, Any]
    tool_results_json: list[dict[str, Any]]
    safety_flagged: bool
    created_at: datetime
    action_proposal: ActionProposalRead | None = None
    citations: list[SourceCitation] = Field(default_factory=list)

    @model_validator(mode="after")
    def populate_citations_from_tools(self) -> "ChatMessageRead":
        if not self.citations and self.tool_results_json:
            extracted: list[SourceCitation] = []
            for entry in self.tool_results_json:
                if entry.get("tool") in {
                    "retrieve_hospital_knowledge",
                    "search_hospital_faq",
                    "search_hospital_policies",
                }:
                    raw_citations = (entry.get("result") or {}).get("citations") or []
                    for item in raw_citations:
                        extracted.append(SourceCitation.model_validate(item))
            self.citations = extracted
        return self


class ChatTurnResponse(BaseModel):
    conversation: ConversationRead
    user_message: ChatMessageRead
    assistant_message: ChatMessageRead
    activity_status: list[str] = Field(default_factory=list)


class AgentStateSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    conversation_id: UUID
    patient_id: UUID
    journey_id: UUID | None = None
    current_journey_stage: str | None = None
    current_intent: str | None = None
    current_task: str | None = None
    extracted_entities_json: dict[str, Any] = Field(default_factory=dict)
    pending_action_json: dict[str, Any] | None = None
    pending_proposal_id: UUID | None = None
    approval_status: str
    executed_tools_json: list[dict[str, Any]] = Field(default_factory=list)
    tool_results_json: list[dict[str, Any]] = Field(default_factory=list)
    last_successful_operation: str | None = None
    remaining_subtasks_json: list[str] = Field(default_factory=list)
    conversation_language: str
    last_checkpoint_id: str | None = None
    updated_at: datetime


class VoiceTranscribeRequest(BaseModel):
    audio_base64: str = Field(min_length=4, max_length=8_000_000)
    mime_type: str = Field(default="audio/webm", max_length=64)
    filename: str = Field(default="recording.webm", max_length=120)
    language: str | None = Field(default=None, min_length=2, max_length=10)


class VoiceTurnRequest(VoiceTranscribeRequest):
    synthesize_audio: bool = True


class VoiceTranscribeResponse(BaseModel):
    transcript: str
    detected_language: str
    confidence: float
    needs_clarification: bool
    provider_name: str


class VoiceSynthesizeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    language: str = Field(default="en", min_length=2, max_length=10)
    voice: str | None = Field(default=None, max_length=32)


class VoiceSynthesizeResponse(BaseModel):
    audio_base64: str
    content_type: str
    language: str
    provider_name: str
    duration_estimate_ms: int | None = None


class VoiceTurnResponse(BaseModel):
    transcription: VoiceTranscribeResponse
    voice_clarification_required: bool = False
    clarification_message: str | None = None
    turn: ChatTurnResponse | None = None
    assistant_audio: VoiceSynthesizeResponse | None = None
