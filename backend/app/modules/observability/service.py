import logging
import math
from collections import Counter
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import utc_now
from app.modules.observability.models import AgentTurnTrace
from app.modules.observability.schemas import ToolOutcome, TraceRead, TraceSummary
from app.modules.patients.models import Patient

logger = logging.getLogger(__name__)


def derive_outcome(agent_out: Any, tools: list[dict[str, Any]]) -> str:
    if agent_out.safety_flagged:
        return "safety"
    if tools and all(not t["success"] for t in tools):
        return "error"
    approval = getattr(agent_out, "approval_status", "none")
    if approval == "executed":
        return "executed"
    if approval == "awaiting_confirmation" or agent_out.proposal_draft is not None:
        return "awaiting_confirmation"
    if any(not t["success"] for t in tools) or agent_out.extracted_entities.get("partial_answer"):
        return "partial"
    if tools and all(t.get("source_count") == 0 for t in tools):
        return "no_evidence"
    return "answered"


class TraceService:
    @staticmethod
    def record(
        db: Session,
        *,
        agent_out: Any,
        conversation_id: UUID,
        patient_id: UUID,
        user_message_id: UUID,
        assistant_message_id: UUID,
        language: str | None,
        voice: bool,
        latency_ms: int,
    ) -> AgentTurnTrace:
        # Names and outcomes only: never tool result payloads or message text.
        tools = [
            {
                "tool": str(t.get("tool", "?")),
                "success": bool(t.get("success", True)),
                "section": t.get("section"),
                "elapsed_ms": t.get("elapsed_ms"),
                "source_count": len((t.get("result") or {}).get("citations") or [])
                if "citations" in (t.get("result") or {})
                else None,
                "top_similarity": (t.get("result") or {}).get("top_similarity"),
                "error_code": None
                if t.get("success", True)
                else str(t.get("error_type") or "error")[:64],
            }
            for t in agent_out.tool_results
        ]
        flow = agent_out.extracted_entities.get("_flow")
        flow = flow if isinstance(flow, dict) else {}
        trace = AgentTurnTrace(
            conversation_id=conversation_id,
            patient_id=patient_id,
            user_message_id=user_message_id,
            assistant_message_id=assistant_message_id,
            channel="voice" if voice else "text",
            language=language,
            intent=agent_out.stored_intent,
            flow_type=flow.get("type"),
            flow_step=flow.get("step"),
            tools_json=tools,
            tool_count=len(tools),
            failed_tool_count=sum(1 for t in tools if not t["success"]),
            latency_ms=latency_ms,
            outcome=derive_outcome(agent_out, tools),
            safety_flagged=bool(agent_out.safety_flagged),
        )
        db.add(trace)
        db.commit()
        logger.info(
            "agent_turn intent=%s latency_ms=%d tools=%s outcome=%s trace_id=%s",
            trace.intent,
            latency_ms,
            ",".join(t["tool"] for t in tools) or "-",
            trace.outcome,
            trace.id,
        )
        return trace

    @staticmethod
    def list_recent(
        db: Session,
        *,
        limit: int = 100,
        intent: str | None = None,
        outcome: str | None = None,
        failed_only: bool = False,
    ) -> list[TraceRead]:
        stmt = (
            select(AgentTurnTrace, Patient)
            .outerjoin(Patient, Patient.id == AgentTurnTrace.patient_id)
            .order_by(AgentTurnTrace.created_at.desc())
            .limit(limit)
        )
        if intent:
            stmt = stmt.where(AgentTurnTrace.intent == intent)
        if outcome:
            stmt = stmt.where(AgentTurnTrace.outcome == outcome)
        if failed_only:
            stmt = stmt.where(AgentTurnTrace.failed_tool_count > 0)
        return [
            TraceRead(
                id=t.id,
                created_at=t.created_at,
                patient_id=t.patient_id,
                patient_name=f"{p.first_name} {p.last_name}" if p else None,
                patient_code=p.patient_code if p else None,
                conversation_id=t.conversation_id,
                channel=t.channel,
                language=t.language,
                intent=t.intent,
                flow_type=t.flow_type,
                flow_step=t.flow_step,
                tools=[ToolOutcome(**x) for x in t.tools_json],
                tool_count=t.tool_count,
                failed_tool_count=t.failed_tool_count,
                latency_ms=t.latency_ms,
                outcome=t.outcome,
                safety_flagged=t.safety_flagged,
            )
            for t, p in db.execute(stmt).all()
        ]

    @staticmethod
    def summary(db: Session, *, hours: int = 24) -> TraceSummary:
        since = utc_now() - timedelta(hours=hours)
        rows = db.scalars(select(AgentTurnTrace).where(AgentTurnTrace.created_at >= since)).all()
        n = len(rows)
        lat = sorted(r.latency_ms for r in rows)
        tools = sum(r.tool_count for r in rows)
        failed = sum(r.failed_tool_count for r in rows)
        return TraceSummary(
            window_hours=hours,
            turns=n,
            voice_share=round(sum(r.channel == "voice" for r in rows) / n, 4) if n else 0.0,
            avg_latency_ms=round(sum(lat) / n) if n else 0,
            p95_latency_ms=lat[max(math.ceil(0.95 * n) - 1, 0)] if n else 0,
            tool_failure_rate=round(failed / tools, 4) if tools else 0.0,
            by_intent=dict(Counter(r.intent or "unknown" for r in rows)),
            by_outcome=dict(Counter(r.outcome for r in rows)),
        )
