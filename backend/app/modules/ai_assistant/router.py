from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.agent.memory import AgentMemoryStore
from app.core.config import get_settings
from app.core.dependencies import get_current_user
from app.core.exceptions import ConflictError, ValidationDomainError
from app.core.rate_limit import require_ai_rate_limit
from app.db.session import get_db
from app.modules.ai_assistant.models import ConversationStatus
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
    RealtimeSessionRequest,
    RealtimeSessionResponse,
    VoiceConsentRead,
    VoiceConsentUpdate,
    VoiceSynthesizeRequest,
    VoiceSynthesizeResponse,
    VoiceTranscribeRequest,
    VoiceTranscribeResponse,
    VoiceTurnRequest,
    VoiceTurnResponse,
)
from app.modules.ai_assistant.voice.consent import (
    get_voice_consent,
    require_voice_consent,
    set_voice_consent,
)
from app.modules.ai_assistant.voice.realtime import (
    mint_realtime_client_secret,
    realtime_base_url,
)
from app.modules.auth.models import User
from app.modules.care.service import CareService

router = APIRouter(prefix="/assistant", tags=["AI Assistant"])


def _conversation_read(db: Session, conv: object, user: User) -> ConversationRead:
    """ConversationRead plus the patient's current unread care-team message count."""
    read = ConversationRead.model_validate(conv)
    try:
        read.unread_care_messages = len(CareService.unread_for_patient(db, actor=user))
    except Exception:  # the badge is best effort
        read.unread_care_messages = 0
    return read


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
    return _conversation_read(db, conv, current_user)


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
    return [_conversation_read(db, c, current_user) for c in items]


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
        channel=payload.channel,
    )
    return ChatTurnResponse(
        conversation=_conversation_read(db, conv, current_user),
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
    return _conversation_read(db, conv, current_user)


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


@router.get("/voice/consent", response_model=VoiceConsentRead)
def read_voice_consent(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> VoiceConsentRead:
    return get_voice_consent(db, current_user)


@router.put("/voice/consent", response_model=VoiceConsentRead)
def update_voice_consent(
    payload: VoiceConsentUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> VoiceConsentRead:
    return set_voice_consent(db, current_user, notice_id=payload.notice_id, granted=payload.granted)


@router.post(
    "/voice/realtime-session",
    response_model=RealtimeSessionResponse,
    summary="Mint a short-lived Azure realtime voice secret for the patient's own conversation",
)
def create_realtime_voice_session(
    payload: RealtimeSessionRequest,
    current_user: Annotated[User, Depends(require_ai_rate_limit)],
    db: Annotated[Session, Depends(get_db)],
) -> RealtimeSessionResponse:
    settings = get_settings()
    require_voice_consent(db, current_user)
    conv = AssistantOrchestrator.get_conversation_for_actor(
        db, conversation_id=payload.conversation_id, actor=current_user
    )
    if conv.status == ConversationStatus.CLOSED:
        raise ValidationDomainError("This conversation is closed; start a new conversation.")
    if settings.VOICE_PROVIDER != "azure_realtime":
        raise ConflictError("Realtime voice is not enabled on this server.")
    minted = mint_realtime_client_secret(settings)
    return RealtimeSessionResponse(
        client_secret=minted["value"],
        expires_at=int(minted["expires_at"]),
        webrtc_url=f"{realtime_base_url(settings)}/calls",
        model=settings.AZURE_OPENAI_REALTIME_DEPLOYMENT,
    )


@router.post(
    "/voice/transcribe",
    response_model=VoiceTranscribeResponse,
    summary="Transcribe patient speech audio into text and detected language",
)
def transcribe_voice_input(
    payload: VoiceTranscribeRequest,
    current_user: Annotated[User, Depends(require_ai_rate_limit)],
    db: Annotated[Session, Depends(get_db)],
) -> VoiceTranscribeResponse:
    require_voice_consent(db, current_user)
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
    db: Annotated[Session, Depends(get_db)],
) -> VoiceSynthesizeResponse:
    require_voice_consent(db, current_user)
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
            conversation=_conversation_read(db, conv, current_user),
            user_message=ChatMessageRead.model_validate(user_msg),
            assistant_message=ChatMessageRead.model_validate(assistant_msg),
            activity_status=list(getattr(assistant_msg, "_activity_status", [])),
        ),
        assistant_audio=audio_schema,
    )
