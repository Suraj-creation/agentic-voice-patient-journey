import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import (
    Base,
    JSONType,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    make_enum,
    utc_now,
)


class ConversationStatus(str, enum.Enum):
    """Status of a persistent AI assistant conversation."""

    ACTIVE = "active"
    INTERRUPTED = "interrupted"
    CLOSED = "closed"


class MessageSender(str, enum.Enum):
    """Message author inside a conversation."""

    PATIENT = "patient"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class ProposalActionType(str, enum.Enum):
    """Validated backend actions that require explicit patient confirmation."""

    BOOK_APPOINTMENT = "BOOK_APPOINTMENT"
    CANCEL_APPOINTMENT = "CANCEL_APPOINTMENT"
    RESCHEDULE_APPOINTMENT = "RESCHEDULE_APPOINTMENT"
    SUBMIT_REGISTRATION = "SUBMIT_REGISTRATION"
    CHECK_IN_VISIT = "CHECK_IN_VISIT"
    UPDATE_PATIENT_PROFILE = "UPDATE_PATIENT_PROFILE"


class ProposalStatus(str, enum.Enum):
    """Lifecycle status of an AI-proposed action."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    EXECUTED = "executed"
    FAILED = "failed"
    EXPIRED = "expired"


class AIConversation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persistent conversation session associated with an authenticated user & patient."""

    __tablename__ = "ai_conversations"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    journey_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("patient_journeys.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    language: Mapped[str] = mapped_column(String(10), default="en", nullable=False)
    status: Mapped[ConversationStatus] = mapped_column(
        make_enum(ConversationStatus, name="ai_conversation_status_enum"),
        default=ConversationStatus.ACTIVE,
        index=True,
        nullable=False,
    )

    messages = relationship(
        "AIMessage",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="AIMessage.created_at.asc()",
    )
    proposals = relationship(
        "AIActionProposal",
        back_populates="conversation",
        cascade="all, delete-orphan",
    )


class AIMessage(UUIDPrimaryKeyMixin, Base):
    """Persistent conversational turn with detected intent and tool output metadata."""

    __tablename__ = "ai_messages"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_conversations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    sender: Mapped[MessageSender] = mapped_column(
        make_enum(MessageSender, name="ai_message_sender_enum"),
        nullable=False,
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    detected_language: Mapped[str] = mapped_column(String(10), default="en", nullable=False)
    intent: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    extracted_entities_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, nullable=False
    )
    tool_results_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType, default=list, nullable=False
    )
    safety_flagged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True, nullable=False
    )

    conversation = relationship("AIConversation", back_populates="messages")
    action_proposal = relationship(
        "AIActionProposal",
        back_populates="message",
        uselist=False,
        cascade="all, delete-orphan",
    )


class AIActionProposal(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Pending action proposal awaiting explicit human confirmation before DB write."""

    __tablename__ = "ai_action_proposals"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_conversations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_messages.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    journey_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("patient_journeys.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    action_type: Mapped[ProposalActionType] = mapped_column(
        make_enum(ProposalActionType, name="ai_proposal_action_type_enum"),
        nullable=False,
    )
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, nullable=False
    )
    status: Mapped[ProposalStatus] = mapped_column(
        make_enum(ProposalStatus, name="ai_proposal_status_enum"),
        default=ProposalStatus.PENDING,
        index=True,
        nullable=False,
    )
    execution_result_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    conversation = relationship("AIConversation", back_populates="proposals")
    message = relationship("AIMessage", back_populates="action_proposal")
