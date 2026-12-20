from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class ToolOutcome(BaseModel):
    tool: str
    success: bool
    error_code: str | None = None
    section: int | None = None
    elapsed_ms: int | None = None
    source_count: int | None = None
    top_similarity: float | None = None


class TraceRead(BaseModel):
    id: UUID
    created_at: datetime
    patient_id: UUID | None
    patient_name: str | None
    patient_code: str | None
    conversation_id: UUID | None
    channel: str
    language: str | None
    intent: str | None
    flow_type: str | None
    flow_step: str | None
    tools: list[ToolOutcome]
    tool_count: int
    failed_tool_count: int
    latency_ms: int
    outcome: str
    safety_flagged: bool


class TraceSummary(BaseModel):
    window_hours: int
    turns: int
    voice_share: float
    avg_latency_ms: int
    p95_latency_ms: int
    tool_failure_rate: float
    by_intent: dict[str, int]
    by_outcome: dict[str, int]
