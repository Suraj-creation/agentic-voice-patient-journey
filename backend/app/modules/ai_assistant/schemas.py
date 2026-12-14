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
                if entry.get("tool") == "retrieve_hospital_knowledge":
                    raw_citations = (entry.get("result") or {}).get("citations") or []
                    for item in raw_citations:
                        extracted.append(SourceCitation.model_validate(item))
            self.citations = extracted
        return self


class ChatTurnResponse(BaseModel):
    conversation: ConversationRead
    user_message: ChatMessageRead
    assistant_message: ChatMessageRead
