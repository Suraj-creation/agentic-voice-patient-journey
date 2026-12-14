import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    Base,
    JSONType,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    utc_now,
)


class AgentCheckpoint(UUIDPrimaryKeyMixin, Base):
    """Persistent LangGraph state snapshot bound to a conversation thread."""

    __tablename__ = "agent_checkpoints"
    __table_args__ = (
        Index(
            "uq_agent_checkpoints_thread_ns_ck",
            "thread_id",
            "checkpoint_ns",
            "checkpoint_id",
            unique=True,
        ),
    )

    thread_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    checkpoint_ns: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    checkpoint_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    parent_checkpoint_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    checkpoint_type: Mapped[str] = mapped_column(String(64), nullable=False)
    checkpoint_blob: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, nullable=False
    )
    pending_writes_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType, default=list, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True, nullable=False
    )


class AgentExecutionState(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Queryable persistent execution state per patient conversation.

    Stored separately from chat message logs, patient journeys, and confirmation proposals.
    """

    __tablename__ = "agent_execution_states"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_conversations.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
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
    current_journey_stage: Mapped[str | None] = mapped_column(String(64), nullable=True)
    current_intent: Mapped[str | None] = mapped_column(String(64), nullable=True)
    current_task: Mapped[str | None] = mapped_column(String(120), nullable=True)
    extracted_entities_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, nullable=False
    )
    pending_action_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONType, nullable=True
    )
    pending_proposal_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    approval_status: Mapped[str] = mapped_column(String(32), default="none", nullable=False)
    executed_tools_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType, default=list, nullable=False
    )
    tool_results_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType, default=list, nullable=False
    )
    last_successful_operation: Mapped[str | None] = mapped_column(String(120), nullable=True)
    remaining_subtasks_json: Mapped[list[str]] = mapped_column(
        JSONType, default=list, nullable=False
    )
    conversation_language: Mapped[str] = mapped_column(String(10), default="en", nullable=False)
    last_checkpoint_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
