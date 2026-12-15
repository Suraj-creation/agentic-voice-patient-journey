from datetime import datetime
from hashlib import sha256
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, Text, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.config import get_settings
from app.core.exceptions import ConflictError, ForbiddenError
from app.db.base import Base, utc_now
from app.modules.ai_assistant.schemas import VoiceConsentRead
from app.modules.auth.models import User, UserRole


class VoiceConsentEvent(Base):
    __tablename__ = "voice_consent_events"
    __table_args__ = (Index("ix_voice_consent_events_user_id_id", "user_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    notice_id: Mapped[str] = mapped_column(String(64))
    notice_text: Mapped[str] = mapped_column(Text())
    granted: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


def _voice_notice() -> tuple[str, str]:
    settings = get_settings()
    names = {
        "azure_openai": "Microsoft Azure OpenAI",
        "azure_realtime": "Microsoft Azure OpenAI",
        "openai": "OpenAI",
        "gemini": "Google Gemini",
        "indictrans2_http": "the configured IndicTrans2 service",
        "indictrans2_local": "local IndicTrans2",
        "deterministic": "local embeddings",
        "mock": "the app's local test provider",
    }
    voice = names[settings.VOICE_PROVIDER]
    chat = names[settings.LLM_PROVIDER]
    translation = names[settings.TRANSLATION_PROVIDER]
    embeddings = names[settings.EMBEDDING_PROVIDER]
    if settings.VOICE_PROVIDER == "azure_realtime":
        helpers = []
        if settings.TRANSLATION_PROVIDER != "mock":
            helpers.append(f"{translation} to translate")
        if settings.EMBEDDING_PROVIDER != "deterministic":
            helpers.append(f"{embeddings} to search hospital policies")
        extras = f", and may use {' and '.join(helpers)}" if helpers else ""
        notice = (
            f"When you use voice, your microphone audio is sent live to {voice}, which "
            "listens to understand what you say and speaks the assistant's replies. The app "
            "does not store your audio. What you say and the replies are saved as text in "
            f"your chat history. The text is also processed by {chat} to prepare replies"
            f"{extras}. You can turn voice off at any time and keep typing instead. Turning "
            "voice off stops new voice processing, and your saved chat history stays available."
        )
    else:
        notice = (
            f"Voice uses {voice} to transcribe recordings and turn reply text into audio. "
            f"Voice turns use {chat} for conversation and may use {translation} for "
            f"translation and {embeddings} for policy search. The app saves accepted "
            "messages in your chat history. You can turn voice off at any time and continue "
            "by typing. Turning voice off prevents new voice processing. Your saved chat "
            "history remains available."
        )
    if settings.VOICE_PROVIDER == "mock":
        notice += " The test speech provider does not transcribe microphone recordings."

    routing = [notice, settings.VOICE_CONSENT_REVISION]
    if "azure_openai" in (settings.LLM_PROVIDER, settings.VOICE_PROVIDER) or (
        settings.VOICE_PROVIDER == "azure_realtime"
    ):
        routing.append(settings.AZURE_OPENAI_ENDPOINT)
    if settings.TRANSLATION_PROVIDER == "indictrans2_http":
        routing.append(settings.INDICTRANS2_ENDPOINT_URL)
    return sha256("\n".join(routing).encode()).hexdigest(), notice


def get_voice_consent(db: Session, actor: User) -> VoiceConsentRead:
    if actor.role != UserRole.PATIENT:
        raise ForbiddenError("Voice is available to authenticated patients.")
    notice_id, notice = _voice_notice()
    latest = db.execute(
        select(VoiceConsentEvent.notice_id, VoiceConsentEvent.granted)
        .where(VoiceConsentEvent.user_id == actor.id)
        .order_by(VoiceConsentEvent.id.desc())
        .limit(1)
    ).one_or_none()
    return VoiceConsentRead(
        notice_id=notice_id,
        notice=notice,
        granted=latest is not None and latest.notice_id == notice_id and latest.granted,
    )


def set_voice_consent(
    db: Session, actor: User, *, notice_id: str, granted: bool
) -> VoiceConsentRead:
    if actor.role != UserRole.PATIENT:
        raise ForbiddenError("Voice is available to authenticated patients.")
    current_id, notice = _voice_notice()
    if granted and notice_id != current_id:
        raise ConflictError("The voice notice changed. Review the current notice to enable voice.")
    db.add(
        VoiceConsentEvent(
            user_id=actor.id, notice_id=current_id, notice_text=notice, granted=granted
        )
    )
    db.commit()
    return VoiceConsentRead(notice_id=current_id, notice=notice, granted=granted)


def require_voice_consent(db: Session, actor: User) -> None:
    if not get_voice_consent(db, actor).granted:
        raise ForbiddenError("Review the voice notice and enable voice before using it.")
