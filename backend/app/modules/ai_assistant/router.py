from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.agent.memory import AgentMemoryStore
from app.core.dependencies import get_current_user
from app.core.rate_limit import require_ai_rate_limit
from app.db.session import get_db
from app.modules.ai_assistant.orchestrator import AssistantOrchestrator
from app.modules.ai_assistant.providers.factory import get_llm_provider
from app.modules.ai_assistant.schemas import (
    ActionProposalRead,
    AgentStateSummaryRead,
    ChatMessageCreateRequest,
    ChatMessageRead,
    ChatTurnResponse,
    ConversationCreateRequest,
    ConversationRead,
    VoiceSynthesizeRequest,
    VoiceSynthesizeResponse,
    VoiceTranscribeRequest,
    VoiceTranscribeResponse,
    VoiceTurnRequest,
    VoiceTurnResponse,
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
        activity_status=list(getattr(assistant_msg, "_activity_status", [])),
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


@router.get(
    "/conversations/{conversation_id}/state",
    response_model=AgentStateSummaryRead,
    summary="Retrieve persistent agent execution state for a conversation",
)
def get_conversation_agent_state(
    conversation_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AgentStateSummaryRead:
    state_row = AgentMemoryStore.require_for_actor(
        db, conversation_id=conversation_id, actor=current_user
    )
    return AgentStateSummaryRead.model_validate(state_row)


@router.post(
    "/voice/transcribe",
    response_model=VoiceTranscribeResponse,
    summary="Transcribe patient speech audio into text and detected language",
)
def transcribe_voice_input(
    payload: VoiceTranscribeRequest,
    current_user: Annotated[User, Depends(require_ai_rate_limit)],
) -> VoiceTranscribeResponse:
    res = AssistantOrchestrator.transcribe_audio(
        actor=current_user,
        audio_base64=payload.audio_base64,
        mime_type=payload.mime_type,
        filename=payload.filename,
        language_hint=payload.language,
    )
    return VoiceTranscribeResponse(
        transcript=res.text,
        detected_language=res.detected_language,
        confidence=res.confidence,
        needs_clarification=res.needs_clarification,
        provider_name=res.provider_name,
    )


@router.post(
    "/voice/synthesize",
    response_model=VoiceSynthesizeResponse,
    summary="Synthesize assistant response text into playable audio in the target language",
)
def synthesize_voice_output(
    payload: VoiceSynthesizeRequest,
    current_user: Annotated[User, Depends(require_ai_rate_limit)],
) -> VoiceSynthesizeResponse:
    res = AssistantOrchestrator.synthesize_speech(
        actor=current_user,
        text=payload.text,
        language=payload.language,
        voice=payload.voice,
    )
    return VoiceSynthesizeResponse(
        audio_base64=res.audio_base64,
        content_type=res.content_type,
        language=res.language,
        provider_name=res.provider_name,
        duration_estimate_ms=res.duration_estimate_ms,
    )


@router.post(
    "/conversations/{conversation_id}/voice",
    response_model=VoiceTurnResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Transcribe voice recording and execute a guarded Patient Journey Agent turn",
)
def send_voice_message(
    conversation_id: UUID,
    payload: VoiceTurnRequest,
    current_user: Annotated[User, Depends(require_ai_rate_limit)],
    db: Annotated[Session, Depends(get_db)],
) -> VoiceTurnResponse:
    provider = get_llm_provider()
    stt_res, needs_clarif, clarif_msg, turn, tts_res = AssistantOrchestrator.process_voice_turn(
        db,
        conversation_id=conversation_id,
        actor=current_user,
        audio_base64=payload.audio_base64,
        mime_type=payload.mime_type,
        filename=payload.filename,
        preferred_language=payload.language,
        llm_provider=provider,
        synthesize_audio=payload.synthesize_audio,
    )
    transcription_schema = VoiceTranscribeResponse(
        transcript=stt_res.text,
        detected_language=stt_res.detected_language,
        confidence=stt_res.confidence,
        needs_clarification=stt_res.needs_clarification,
        provider_name=stt_res.provider_name,
    )
    audio_schema = (
        VoiceSynthesizeResponse(
            audio_base64=tts_res.audio_base64,
            content_type=tts_res.content_type,
            language=tts_res.language,
            provider_name=tts_res.provider_name,
            duration_estimate_ms=tts_res.duration_estimate_ms,
        )
        if tts_res is not None
        else None
    )
    if turn is None:
        return VoiceTurnResponse(
            transcription=transcription_schema,
            voice_clarification_required=needs_clarif,
            clarification_message=clarif_msg,
            turn=None,
            assistant_audio=audio_schema,
        )

    conv, user_msg, assistant_msg = turn
    return VoiceTurnResponse(
        transcription=transcription_schema,
        voice_clarification_required=needs_clarif,
        clarification_message=clarif_msg,
        turn=ChatTurnResponse(
            conversation=ConversationRead.model_validate(conv),
            user_message=ChatMessageRead.model_validate(user_msg),
            assistant_message=ChatMessageRead.model_validate(assistant_msg),
            activity_status=list(getattr(assistant_msg, "_activity_status", [])),
        ),
        assistant_audio=audio_schema,
    )
