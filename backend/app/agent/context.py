from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenError, NotFoundError
from app.modules.ai_assistant.context_manager import ContextManager
from app.modules.ai_assistant.models import AIActionProposal, AIConversation, ProposalStatus
from app.modules.auth.models import User, UserRole


class AgentContextLoader:
    """Loads authenticated, permission-verified patient journey & pending approval context."""

    @staticmethod
    def load_for_actor(
        db: Session,
        *,
        actor: User,
        conversation_id: UUID,
        journey_id: UUID | None = None,
    ) -> dict[str, Any]:
        if actor.role != UserRole.PATIENT:
            raise ForbiddenError("Only authenticated patients can invoke the patient agent.")

        conv = db.get(AIConversation, conversation_id)
        if conv is None:
            raise NotFoundError("Conversation not found.")
        if conv.user_id != actor.id:
            raise ForbiddenError("You do not have permission to access this conversation.")

        patient_ctx = ContextManager.build_patient_context(
            db, actor=actor, journey_id=journey_id or conv.journey_id
        )

        pending = db.scalar(
            select(AIActionProposal)
            .where(
                AIActionProposal.conversation_id == conv.id,
                AIActionProposal.user_id == actor.id,
                AIActionProposal.status == ProposalStatus.PENDING,
            )
            .order_by(AIActionProposal.created_at.desc())
        )

        return {
            **patient_ctx,
            "conversation_id": str(conv.id),
            "conversation_language": conv.language,
            "pending_proposal_id": str(pending.id) if pending else None,
            "pending_action": (
                {
                    "action_type": pending.action_type.value,
                    "summary": pending.summary,
                    "payload_json": pending.payload_json,
                }
                if pending
                else None
            ),
        }
