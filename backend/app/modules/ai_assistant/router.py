from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.rate_limit import require_ai_rate_limit
from app.db.session import get_db
from app.modules.ai_assistant.orchestrator import AssistantOrchestrator
from app.modules.ai_assistant.providers.factory import get_llm_provider
from app.modules.ai_assistant.schemas import (
    ActionProposalRead,
    ChatMessageCreateRequest,
    ChatMessageRead,
    ChatTurnResponse,
    ConversationCreateRequest,
    ConversationRead,
)
from app.modules.auth.models import User

router = APIRouter(prefix="/assistant", tags=["AI Assistant"])


@router.post(
    "/conversations",
    response_model=ConversationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create or resume an authenticated AI assistant conversation",
)
def create_or_resume_conversation(
    payload: ConversationCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ConversationRead:
    conv = AssistantOrchestrator.create_or_resume_conversation(
        db, actor=current_user, journey_id=payload.journey_id, language=payload.language
    )
    return ConversationRead.model_validate(conv)


@router.get(
    "/conversations",
    response_model=list[ConversationRead],
    summary="List conversations for authenticated user",
)
def list_conversations(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ConversationRead]:
    items = AssistantOrchestrator.list_conversations(db, actor=current_user)
    return [ConversationRead.model_validate(c) for c in items]


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=list[ChatMessageRead],
    summary="Retrieve persistent conversation history",
)
def get_conversation_messages(
    conversation_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ChatMessageRead]:
    msgs = AssistantOrchestrator.get_messages(
        db, conversation_id=conversation_id, actor=current_user
    )
    return [ChatMessageRead.model_validate(m) for m in msgs]


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=ChatTurnResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Send a message to the AI journey assistant",
)
def send_message(
    conversation_id: UUID,
    payload: ChatMessageCreateRequest,
    current_user: Annotated[User, Depends(require_ai_rate_limit)],
    db: Annotated[Session, Depends(get_db)],
) -> ChatTurnResponse:
    provider = get_llm_provider()
    conv, user_msg, assistant_msg = AssistantOrchestrator.send_message(
        db,
        conversation_id=conversation_id,
        actor=current_user,
        content=payload.content,
        llm_provider=provider,
        preferred_language=payload.language,
    )
    return ChatTurnResponse(
        conversation=ConversationRead.model_validate(conv),
        user_message=ChatMessageRead.model_validate(user_msg),
        assistant_message=ChatMessageRead.model_validate(assistant_msg),
    )


@router.post(
    "/conversations/{conversation_id}/interrupt",
    response_model=ConversationRead,
    summary="Mark a conversation interrupted so it can be resumed later",
)
def interrupt_conversation(
    conversation_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ConversationRead:
    conv = AssistantOrchestrator.interrupt_conversation(
        db, conversation_id=conversation_id, actor=current_user
    )
    return ConversationRead.model_validate(conv)


@router.post(
    "/proposals/{proposal_id}/confirm",
    response_model=ActionProposalRead,
    summary="Explicitly confirm and execute an AI-proposed appointment action",
)
def confirm_proposal(
    proposal_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ActionProposalRead:
    proposal = AssistantOrchestrator.confirm_proposal(
        db, proposal_id=proposal_id, actor=actor_from(current_user)
    )
    return ActionProposalRead.model_validate(proposal)


def actor_from(user: User) -> User:
    return user


@router.post(
    "/proposals/{proposal_id}/reject",
    response_model=ActionProposalRead,
    summary="Reject an AI-proposed action",
)
def reject_proposal(
    proposal_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ActionProposalRead:
    proposal = AssistantOrchestrator.reject_proposal(
        db, proposal_id=proposal_id, actor=current_user
    )
    return ActionProposalRead.model_validate(proposal)
