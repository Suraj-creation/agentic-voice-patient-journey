import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JSONType, UUIDPrimaryKeyMixin, utc_now


class AgentTurnTrace(UUIDPrimaryKeyMixin, Base):
    """One row per agent turn: names and outcomes only, never message text or tool payloads."""

    __tablename__ = "agent_turn_traces"

    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("ai_conversations.id", ondelete="SET NULL"), index=True
    )
    patient_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patients.id", ondelete="SET NULL"), index=True
    )
    user_message_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    assistant_message_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    channel: Mapped[str] = mapped_column(String(8), nullable=False)
    language: Mapped[str | None] = mapped_column(String(10), nullable=True)
    intent: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    flow_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    flow_step: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tools_json: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)
    tool_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_tool_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    outcome: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    safety_flagged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True, nullable=False
    )
