import logging
import time
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.agent.agent import PatientJourneyAgent
from app.agent.approval import ApprovalManager
from app.agent.memory import AgentMemoryStore
from app.core.config import get_settings
from app.core.exceptions import (
    ExternalServiceError,
    ForbiddenError,
    NotFoundError,
    ValidationDomainError,
)
from app.db.base import utc_now
from app.modules.ai_assistant.context_manager import ContextManager
from app.modules.ai_assistant.entities import ExtractedEntities
from app.modules.ai_assistant.guardrails import get_insufficient_rag_message
from app.modules.ai_assistant.intent import AssistantIntent, detect_language
from app.modules.ai_assistant.models import (
    AIActionProposal,
    AIConversation,
    AIMessage,
    ConversationStatus,
    MessageSender,
    ProposalActionType,
    ProposalStatus,
)
from app.modules.ai_assistant.providers.base import LLMMessage, LLMProvider
from app.modules.ai_assistant.providers.mock import MockLLMProvider
from app.modules.ai_assistant.tools import (
    AssistantToolkit,
    AvailabilityArgs,
    BookAppointmentArgs,
    SearchDoctorsArgs,
)
from app.modules.ai_assistant.translation.base import TranslationProvider
from app.modules.ai_assistant.translation.factory import get_translation_provider
from app.modules.ai_assistant.translation.languages import normalize_language_code
from app.modules.ai_assistant.translation.mock import MockMultilingualProvider
from app.modules.ai_assistant.translation.safety import TranslationSafetyValidator
from app.modules.ai_assistant.voice.base import (
    SpeechSynthesisResult,
    SpeechToTextProvider,
    SpeechTranscriptionResult,
    TextToSpeechProvider,
)
from app.modules.ai_assistant.voice.consent import get_voice_consent, require_voice_consent
from app.modules.ai_assistant.voice.factory import get_stt_provider, get_tts_provider
from app.modules.ai_assistant.voice.providers import decode_and_validate_audio
from app.modules.appointments.service import AppointmentService
from app.modules.auth.models import User, UserRole
from app.modules.journeys.models import JourneyStatus
from app.modules.journeys.service import JourneyService
from app.modules.observability.service import TraceService
from app.modules.patients.service import PatientService
from app.modules.rag.embeddings.base import EmbeddingProvider
from app.modules.rag.embeddings.factory import get_embedding_provider

logger = logging.getLogger(__name__)


class AssistantOrchestrator:
    """Coordinates conversation persistence, intent/entity extraction, tools, and proposals."""

    @staticmethod
    def _ensure_patient_caller(actor: User) -> None:
        if actor.role != UserRole.PATIENT:
            raise ForbiddenError("Only authenticated patients can use the patient AI assistant.")

    @staticmethod
    def create_or_resume_conversation(
        db: Session,
        *,
        actor: User,
        journey_id: UUID | None = None,
        language: str | None = None,
    ) -> AIConversation:
        AssistantOrchestrator._ensure_patient_caller(actor)
        patient = PatientService.get_for_user(db, user_id=actor.id)
        effective_lang = (
            normalize_language_code(language)
            if language is not None
            else normalize_language_code(patient.preferred_language)
        )

        target_journey_id = journey_id
        if target_journey_id is not None:
            journey = JourneyService.get_for_actor(db, journey_id=target_journey_id, actor=actor)
            target_journey_id = journey.id
        else:
            try:
                target_journey_id = JourneyService.get_current_journey(db, actor=actor).id
            except NotFoundError:
                target_journey_id = None

        stmt = select(AIConversation).where(
            AIConversation.user_id == actor.id,
            AIConversation.status != ConversationStatus.CLOSED,
        )
        if target_journey_id is not None:
            stmt = stmt.where(AIConversation.journey_id == target_journey_id)
        existing = db.scalar(stmt.order_by(AIConversation.updated_at.desc()))

        if existing is not None:
            dirty = False
            if existing.status == ConversationStatus.INTERRUPTED:
                existing.status = ConversationStatus.ACTIVE
                dirty = True
            if language is not None and existing.language != effective_lang:
                existing.language = effective_lang
                patient.preferred_language = effective_lang
                dirty = True
            if dirty:
                db.commit()
                db.refresh(existing)
            return existing

        if language is not None and patient.preferred_language != effective_lang:
            patient.preferred_language = effective_lang

        conv = AIConversation(
            user_id=actor.id,
            patient_id=patient.id,
            journey_id=target_journey_id,
            language=effective_lang,
            status=ConversationStatus.ACTIVE,
        )
        db.add(conv)
        db.commit()
        db.refresh(conv)
        return conv

    @staticmethod
    def list_conversations(db: Session, *, actor: User) -> list[AIConversation]:
        AssistantOrchestrator._ensure_patient_caller(actor)
        return list(
            db.scalars(
                select(AIConversation)
                .where(AIConversation.user_id == actor.id)
                .order_by(AIConversation.updated_at.desc())
            ).all()
        )

    @staticmethod
    def get_conversation_for_actor(
        db: Session, *, conversation_id: UUID, actor: User
    ) -> AIConversation:
        conv = db.get(AIConversation, conversation_id)
        if conv is None:
            raise NotFoundError("Conversation not found.")
        if conv.user_id != actor.id:
            raise ForbiddenError("You do not have permission to access this conversation.")
        return conv

    @staticmethod
    def get_messages(db: Session, *, conversation_id: UUID, actor: User) -> list[AIMessage]:
        conv = AssistantOrchestrator.get_conversation_for_actor(
            db, conversation_id=conversation_id, actor=actor
        )
        return list(
            db.scalars(
                select(AIMessage)
                .options(joinedload(AIMessage.action_proposal))
                .where(AIMessage.conversation_id == conv.id)
                .order_by(AIMessage.created_at.asc())
            )
            .unique()
            .all()
        )

    @staticmethod
    def interrupt_conversation(
        db: Session, *, conversation_id: UUID, actor: User
    ) -> AIConversation:
        conv = AssistantOrchestrator.get_conversation_for_actor(
            db, conversation_id=conversation_id, actor=actor
        )
        conv.status = ConversationStatus.INTERRUPTED
        db.commit()
        db.refresh(conv)
        return conv

    @staticmethod
    def _handle_intent_and_tools(
        db: Session,
        *,
        actor: User,
        conv: AIConversation,
        intent: AssistantIntent,
        entities: ExtractedEntities,
        context_summary: dict[str, Any],
        user_text: str,
        english_query_text: str,
        target_language: str,
        embedding_provider: EmbeddingProvider,
    ) -> tuple[str, list[dict[str, Any]], dict[str, Any] | None, bool, bool]:
        tool_results: list[dict[str, Any]] = []
        proposal_draft: dict[str, Any] | None = None

        if intent == AssistantIntent.SEARCH_DOCTORS:
            docs = AssistantToolkit.search_doctors(
                db,
                args=SearchDoctorsArgs(
                    specialisation_or_department=entities.department_or_specialisation,
                    doctor_name=entities.doctor_name,
                ),
            )
            tool_results.append({"tool": "search_doctors", "result": docs})
            if not docs:
                return (
                    "No active doctors matched your search criteria.",
                    tool_results,
                    None,
                    False,
                    False,
                )
            summary = "; ".join(
                f"{d['full_name']} ({d['specialisation']}, {d['department_name']})"
                for d in docs[:5]
            )
            return f"Available doctors: {summary}.", tool_results, None, False, False

        if intent == AssistantIntent.CHECK_AVAILABILITY:
            target_date = entities.preferred_date or (date.today() + timedelta(days=1))
            docs = (
                AssistantToolkit.search_doctors(
                    db,
                    args=SearchDoctorsArgs(
                        specialisation_or_department=entities.department_or_specialisation,
                        doctor_name=entities.doctor_name,
                    ),
                )
                if (entities.department_or_specialisation or entities.doctor_name)
                else []
            )
            doc_id = UUID(docs[0]["doctor_id"]) if len(docs) == 1 else None
            slots = AssistantToolkit.get_appointment_availability(
                db, args=AvailabilityArgs(target_date=target_date, doctor_id=doc_id)
            )
            tool_results.append({"tool": "get_appointment_availability", "result": slots})
            if not slots:
                return (
                    f"No open appointment slots were found for {target_date.isoformat()}. "
                    "Please try another date or department.",
                    tool_results,
                    None,
                    False,
                    False,
                )
            preview = "; ".join(f"{s['doctor_name']} at {s['scheduled_at']}" for s in slots[:4])
            return (
                f"Open slots for {target_date.isoformat()}: {preview}.",
                tool_results,
                None,
                False,
                False,
            )

        if intent == AssistantIntent.BOOK_APPOINTMENT:
            if context_summary.get("journey_status") == JourneyStatus.INTERRUPTED.value:
                return (
                    "Your current patient journey is paused/interrupted. Please resume your "
                    "journey on the Journey Tracker before booking an appointment.",
                    tool_results,
                    None,
                    False,
                    False,
                )

            docs = AssistantToolkit.search_doctors(
                db,
                args=SearchDoctorsArgs(
                    specialisation_or_department=entities.department_or_specialisation,
                    doctor_name=entities.doctor_name,
                ),
            )
            tool_results.append({"tool": "search_doctors", "result": docs})
            if not docs:
                return (
                    "I could not find an active doctor matching that specialty/name. "
                    "Please specify a department (e.g., Cardiology) or view the Doctor Directory.",
                    tool_results,
                    None,
                    False,
                    False,
                )

            target_date = entities.preferred_date or (date.today() + timedelta(days=1))
            chosen_doc_id = UUID(docs[0]["doctor_id"]) if len(docs) == 1 else None
            slots = AssistantToolkit.get_appointment_availability(
                db, args=AvailabilityArgs(target_date=target_date, doctor_id=chosen_doc_id)
            )
            tool_results.append({"tool": "get_appointment_availability", "result": slots})

            if not slots:
                return (
                    f"No appointment slots are available on {target_date.isoformat()} for "
                    f"{docs[0]['full_name']}. Please pick another date.",
                    tool_results,
                    None,
                    False,
                    False,
                )

            chosen_slot = slots[0]
            if entities.preferred_time:
                for s in slots:
                    if entities.preferred_time in s["scheduled_at"]:
                        chosen_slot = s
                        break
            elif entities.slot_index and 1 <= entities.slot_index <= len(slots):
                chosen_slot = slots[entities.slot_index - 1]

            # Validate proposal payload with Pydantic before persisting
            validated_args = BookAppointmentArgs(
                doctor_id=UUID(chosen_slot["doctor_id"]),
                journey_id=UUID(context_summary["journey_id"])
                if context_summary.get("journey_id")
                else None,
                scheduled_at=datetime.fromisoformat(chosen_slot["scheduled_at"]),
                duration_minutes=chosen_slot["duration_minutes"],
                reason_for_visit=entities.reason_for_visit or "Scheduled via AI assistant",
            )
            proposal_draft = {
                "action_type": ProposalActionType.BOOK_APPOINTMENT,
                "summary": (
                    f"Book appointment with {chosen_slot['doctor_name']} at "
                    f"{chosen_slot['scheduled_at']}"
                ),
                "payload_json": validated_args.model_dump(mode="json"),
            }
            return (
                f"I found an open slot with {chosen_slot['doctor_name']} at "
                f"{chosen_slot['scheduled_at']}. Please confirm below if you would like me to "
                "complete this booking.",
                tool_results,
                proposal_draft,
                False,
                False,
            )

        if intent == AssistantIntent.CHECK_APPOINTMENT:
            appts = AppointmentService.list_for_actor(db, actor=actor)
            serialized = [
                {
                    "appointment_id": str(a.id),
                    "scheduled_at": a.scheduled_at.isoformat(),
                    "status": a.status.value,
                }
                for a in appts
            ]
            tool_results.append({"tool": "list_appointments", "result": serialized})
            active = [a for a in serialized if a["status"] in {"confirmed", "pending"}]
            if not active:
                return (
                    "You currently have no upcoming confirmed appointments.",
                    tool_results,
                    None,
                    False,
                    False,
                )
            return (
                f"Your next appointment is scheduled for {active[0]['scheduled_at']} "
                f"(status: {active[0]['status']}).",
                tool_results,
                None,
                False,
                False,
            )

        if intent == AssistantIntent.CHECK_JOURNEY_STATUS:
            j_info = AssistantToolkit.get_journey_status(
                db, actor=actor, journey_id=conv.journey_id
            )
            tool_results.append({"tool": "get_journey_status", "result": j_info})
            if not j_info["found"]:
                return (
                    "You do not have an active patient journey yet.",
                    tool_results,
                    None,
                    False,
                    False,
                )
            return (
                f"Your current journey stage is {j_info['current_stage']} "
                f"(status: {j_info['status']}).",
                tool_results,
                None,
                False,
                False,
            )

        if intent == AssistantIntent.CHECK_REGISTRATION_STATUS:
            reg_info = AssistantToolkit.get_registration_status(db, actor=actor)
            tool_results.append({"tool": "get_registration_status", "result": reg_info})
            return (
                f"Your registration verification status is: {reg_info['verification_status']}.",
                tool_results,
                None,
                False,
                False,
            )

        if intent == AssistantIntent.CHECK_QUEUE_STATUS:
            q_info = AssistantToolkit.get_queue_status(db, actor=actor)
            tool_results.append({"tool": "get_queue_status", "result": q_info})
            if not q_info["found"]:
                return (
                    "You do not have an active queue ticket yet. Once checked in at the hospital, "
                    "your live queue ticket and position appear under Visit & Queue Status.",
                    tool_results,
                    None,
                    False,
                    False,
                )
            return (
                f"Your queue ticket is {q_info['ticket_code']} (status: {q_info['queue_status']}). "
                f"Patients ahead of you: {q_info['position_ahead']}. "
                f"Estimated wait time: ~{q_info['estimated_wait_minutes']} minutes "
                f"({q_info['wait_time_disclaimer']})",
                tool_results,
                None,
                False,
                False,
            )

        if intent == AssistantIntent.DISCHARGE_INSTRUCTIONS:
            dis_info = AssistantToolkit.get_discharge_instructions(
                db, actor=actor, requested_language=target_language
            )
            tool_results.append({"tool": "get_discharge_instructions", "result": dis_info})
            if not dis_info.get("found"):
                return (
                    dis_info.get("detail")
                    or "No discharge record was found for your latest visit.",
                    tool_results,
                    None,
                    False,
                    False,
                )
            notice = dis_info.get("clinical_notice")
            instructions = dis_info.get("instructions_text", "")
            status_val = dis_info.get("approval_status", "draft")
            header = (
                f"Discharge Status: {status_val} "
                f"(clinically_approved={dis_info.get('is_clinically_approved')}, "
                f"translation_approved={dis_info.get('translation_approved')})."
            )
            parts = [header]
            if notice:
                parts.append(notice)
            if not dis_info.get("is_clinically_approved"):
                parts.append(
                    "Note: These instructions are still a clinical draft awaiting doctor/admin "
                    "approval and cannot yet be relied upon as final discharge instructions."
                )
            parts.append(f"Instructions ({dis_info.get('source_language', 'en')}): {instructions}")
            if dis_info.get("is_clinically_approved") and any(
                w in english_query_text.lower()
                for w in ("explain", "understand", "meaning", "simplify", "summary")
            ):
                parts.append(
                    "Guidance on your approved instructions: Please follow every instruction, "
                    "timing, and warning listed verbatim above without changing any dosages or "
                    "restrictions. If anything feels unclear or symptoms worsen, contact hospital "
                    "clinical staff directly."
                )
            # Clinical guardrail: never allow LLM rewrite or unapproved MT on discharge instructions
            return "\n\n".join(parts), tool_results, None, True, True

        if intent == AssistantIntent.CHECK_FOLLOW_UP:
            fu_info = AssistantToolkit.get_follow_up_info(db, actor=actor)
            tool_results.append({"tool": "get_follow_up_info", "result": fu_info})
            follow_ups = fu_info["follow_ups"]
            if not follow_ups:
                return (
                    "You have no follow-up visits scheduled at this time.",
                    tool_results,
                    None,
                    False,
                    False,
                )
            latest = follow_ups[0]
            notes_part = f" Notes: {latest['notes']}." if latest.get("notes") else ""
            fu_notifs = [
                n for n in fu_info.get("notifications", []) if n.get("type") == "follow_up_reminder"
            ]
            rem_part = f" Reminder status: {fu_notifs[0]['delivery_status']}." if fu_notifs else ""
            return (
                f"Your follow-up is scheduled for {latest['scheduled_date']} "
                f"(status: {latest['status']}).{notes_part}{rem_part}",
                tool_results,
                None,
                False,
                False,
            )

        if intent == AssistantIntent.HOSPITAL_FAQ:
            rag_result = AssistantToolkit.retrieve_hospital_knowledge(
                db,
                english_query=english_query_text,
                embedding_provider=embedding_provider,
            )
            tool_results.append({"tool": "retrieve_hospital_knowledge", "result": rag_result})
            if not rag_result["sufficient_evidence"]:
                return (
                    get_insufficient_rag_message(target_language),
                    tool_results,
                    None,
                    True,
                    True,
                )
            citations = rag_result["citations"]
            grounded_snippets = "\n".join(f"- {c['snippet']}" for c in citations[:2])
            source_titles = ", ".join(dict.fromkeys(c["title"] for c in citations))
            return (
                f"Based on verified hospital information:\n{grounded_snippets}\n\n"
                f"Sources: {source_titles}",
                tool_results,
                None,
                False,
                False,
            )

        stage = context_summary.get("current_stage") or "not started"
        return (
            "I can help you search doctors, check availability, propose an appointment booking, "
            f"look up hospital policies, or check queue and follow-ups. Current stage: {stage}.",
            tool_results,
            None,
            False,
            False,
        )

    @staticmethod
    def send_message(
        db: Session,
        *,
        conversation_id: UUID,
        actor: User,
        content: str,
        llm_provider: LLMProvider,
        preferred_language: str | None = None,
        embedding_provider: EmbeddingProvider | None = None,
        translation_provider: TranslationProvider | None = None,
        reference_now: datetime | None = None,
        speech_confidence: float | None = None,
        channel: str = "text",
    ) -> tuple[AIConversation, AIMessage, AIMessage]:
        started = time.perf_counter()
        AssistantOrchestrator._ensure_patient_caller(actor)
        conv = AssistantOrchestrator.get_conversation_for_actor(
            db, conversation_id=conversation_id, actor=actor
        )
        if conv.status == ConversationStatus.CLOSED:
            raise ValidationDomainError("This conversation is closed; start a new conversation.")
        if conv.status == ConversationStatus.INTERRUPTED:
            conv.status = ConversationStatus.ACTIVE

        patient = PatientService.get_for_user(db, user_id=actor.id)
        script_lang = detect_language(content)
        explicit_lang = (
            normalize_language_code(preferred_language) if preferred_language is not None else None
        )
        if explicit_lang is not None:
            target_language = explicit_lang
            conv.language = target_language
            patient.preferred_language = target_language
        elif script_lang != "en":
            # Reply in this turn's script without saving it anywhere: one Devanagari word from
            # speech-to-text must not switch the rest of the conversation. Only an explicit
            # choice changes the conversation or profile language.
            target_language = script_lang
        else:
            target_language = normalize_language_code(
                conv.language or patient.preferred_language or "en"
            )

        translator = translation_provider or get_translation_provider()
        embedder = embedding_provider or get_embedding_provider()

        # Normalize Indic/non-English user input to English for deterministic fallback & RAG search
        english_query_text = content.strip()
        if script_lang != "en":
            try:
                english_query_text = translator.translate(
                    content.strip(),
                    source_language=script_lang,
                    target_language="en",
                ).translated_text
            except ExternalServiceError:
                english_query_text = (
                    MockMultilingualProvider()
                    .translate(
                        content.strip(),
                        source_language=script_lang,
                        target_language="en",
                    )
                    .translated_text
                )

        prior_messages = AssistantOrchestrator.get_messages(
            db, conversation_id=conv.id, actor=actor
        )
        history = [LLMMessage(role=m.sender.value, content=m.content) for m in prior_messages[-8:]]

        context_summary = ContextManager.build_patient_context(
            db, actor=actor, journey_id=conv.journey_id
        )

        # Step 1-3: Run stateful LangGraph Patient Journey Agent
        agent_out = PatientJourneyAgent.run_turn(
            db,
            actor=actor,
            patient_id=patient.id,
            conv=conv,
            prior_messages=prior_messages,
            history=history,
            user_input=content,
            normalized_english_input=english_query_text,
            target_language=target_language,
            context_summary=context_summary,
            llm_provider=llm_provider,
            embedding_provider=embedder,
            reference_now=reference_now,
            speech_confidence=speech_confidence,
        )
        stored_intent = agent_out.stored_intent

        user_msg = AIMessage(
            conversation_id=conv.id,
            sender=MessageSender.PATIENT,
            content=content.strip(),
            detected_language=target_language,
            intent=stored_intent,
            extracted_entities_json=agent_out.extracted_entities,
        )
        db.add(user_msg)
        db.flush()

        # Step 2: Medical safety guardrail
        if agent_out.safety_flagged:
            assistant_msg = AIMessage(
                conversation_id=conv.id,
                sender=MessageSender.ASSISTANT,
                content=agent_out.reply_text,
                detected_language=target_language,
                intent=stored_intent,
                extracted_entities_json=agent_out.extracted_entities,
                tool_results_json=agent_out.tool_results,
                safety_flagged=True,
            )
            db.add(assistant_msg)
            conv.updated_at = utc_now()
            db.commit()
            db.refresh(conv)
            db.refresh(user_msg)
            db.refresh(assistant_msg)
            assistant_msg._activity_status = agent_out.activity_status  # type: ignore[attr-defined]
            AssistantOrchestrator._record_trace(
                db,
                agent_out,
                conv,
                patient.id,
                user_msg,
                assistant_msg,
                target_language,
                channel == "voice" or speech_confidence is not None,
                started,
            )
            return conv, user_msg, assistant_msg

        final_text = agent_out.reply_text
        tool_results = agent_out.tool_results
        proposal_draft = agent_out.proposal_draft

        if (
            target_language != "en"
            and not agent_out.skip_translation
            and (isinstance(llm_provider, MockLLMProvider) or detect_language(final_text) == "en")
        ):
            try:
                tr_result = translator.translate(
                    final_text,
                    source_language="en",
                    target_language=target_language,
                )
                validation = TranslationSafetyValidator.validate(
                    source_text=final_text,
                    translated_text=tr_result.translated_text,
                    source_language="en",
                    target_language=target_language,
                )
                if validation.is_valid:
                    final_text = validation.safe_text
                else:
                    final_text = (
                        f"{final_text}\n\n"
                        f"[Translation safety check failed ({validation.reason}); "
                        "showing verified English source text.]"
                    )
            except ExternalServiceError:
                pass

        assistant_msg = AIMessage(
            conversation_id=conv.id,
            sender=MessageSender.ASSISTANT,
            content=final_text,
            detected_language=target_language,
            intent=stored_intent,
            extracted_entities_json={
                **agent_out.extracted_entities,
                **({"offered_slots": agent_out.offered_slots} if agent_out.offered_slots else {}),
            },
            tool_results_json=tool_results,
            safety_flagged=False,
        )
        db.add(assistant_msg)
        db.flush()

        if proposal_draft is not None:
            settings = get_settings()
            proposal = AIActionProposal(
                conversation_id=conv.id,
                message_id=assistant_msg.id,
                user_id=actor.id,
                journey_id=UUID(context_summary["journey_id"])
                if context_summary.get("journey_id")
                else None,
                action_type=proposal_draft["action_type"],
                summary=proposal_draft["summary"],
                payload_json=proposal_draft["payload_json"],
                status=ProposalStatus.PENDING,
                expires_at=utc_now() + timedelta(minutes=settings.ACTION_PROPOSAL_TTL_MINUTES),
            )
            db.add(proposal)
            db.flush()
            exec_state = AgentMemoryStore.get_for_actor(db, conversation_id=conv.id, actor=actor)
            if exec_state is not None:
                exec_state.pending_proposal_id = proposal.id

        conv.updated_at = utc_now()
        db.commit()
        db.refresh(conv)
        db.refresh(user_msg)
        db.refresh(assistant_msg)
        assistant_msg._activity_status = agent_out.activity_status  # type: ignore[attr-defined]
        AssistantOrchestrator._record_trace(
            db,
            agent_out,
            conv,
            patient.id,
            user_msg,
            assistant_msg,
            target_language,
            channel == "voice" or speech_confidence is not None,
            started,
        )
        return conv, user_msg, assistant_msg

    @staticmethod
    def _record_trace(
        db: Session,
        agent_out: Any,
        conv: AIConversation,
        patient_id: UUID,
        user_msg: AIMessage,
        assistant_msg: AIMessage,
        language: str,
        voice: bool,
        started: float,
    ) -> None:
        try:
            TraceService.record(
                db,
                agent_out=agent_out,
                conversation_id=conv.id,
                patient_id=patient_id,
                user_message_id=user_msg.id,
                assistant_message_id=assistant_msg.id,
                language=language,
                voice=voice,
                latency_ms=round((time.perf_counter() - started) * 1000),
            )
        except Exception:
            db.rollback()
            logger.exception("agent_turn trace failed")

    @staticmethod
    def confirm_proposal(db: Session, *, proposal_id: UUID, actor: User) -> AIActionProposal:
        AssistantOrchestrator._ensure_patient_caller(actor)
        return ApprovalManager.execute_proposal(db, proposal_id=proposal_id, actor=actor)

    @staticmethod
    def reject_proposal(db: Session, *, proposal_id: UUID, actor: User) -> AIActionProposal:
        AssistantOrchestrator._ensure_patient_caller(actor)
        return ApprovalManager.reject_proposal(db, proposal_id=proposal_id, actor=actor)

    @staticmethod
    def transcribe_audio(
        *,
        actor: User,
        audio_base64: str,
        mime_type: str,
        filename: str = "recording.webm",
        language_hint: str | None = None,
        stt_provider: SpeechToTextProvider | None = None,
    ) -> SpeechTranscriptionResult:
        AssistantOrchestrator._ensure_patient_caller(actor)
        audio_bytes, clean_mime = decode_and_validate_audio(audio_base64, mime_type)
        provider = stt_provider or get_stt_provider()
        return provider.transcribe(
            audio_bytes=audio_bytes,
            mime_type=clean_mime,
            filename=filename,
            language_hint=language_hint,
        )

    @staticmethod
    def synthesize_speech(
        *,
        actor: User,
        text: str,
        language: str = "en",
        voice: str | None = None,
        tts_provider: TextToSpeechProvider | None = None,
    ) -> SpeechSynthesisResult:
        AssistantOrchestrator._ensure_patient_caller(actor)
        provider = tts_provider or get_tts_provider()
        return provider.synthesize(text=text, language=language, voice=voice)

    @staticmethod
    def process_voice_turn(
        db: Session,
        *,
        conversation_id: UUID,
        actor: User,
        audio_base64: str,
        mime_type: str,
        filename: str = "recording.webm",
        preferred_language: str | None = None,
        llm_provider: LLMProvider,
        stt_provider: SpeechToTextProvider | None = None,
        tts_provider: TextToSpeechProvider | None = None,
        synthesize_audio: bool = True,
    ) -> tuple[
        SpeechTranscriptionResult,
        bool,
        str | None,
        tuple[AIConversation, AIMessage, AIMessage] | None,
        SpeechSynthesisResult | None,
    ]:
        AssistantOrchestrator._ensure_patient_caller(actor)
        AssistantOrchestrator.get_conversation_for_actor(
            db, conversation_id=conversation_id, actor=actor
        )
        require_voice_consent(db, actor)
        stt_res = AssistantOrchestrator.transcribe_audio(
            actor=actor,
            audio_base64=audio_base64,
            mime_type=mime_type,
            filename=filename,
            language_hint=preferred_language,
            stt_provider=stt_provider,
        )
        require_voice_consent(db, actor)
        if stt_res.needs_clarification:
            clarif_prompt = (
                "I could not transcribe your speech clearly. Please speak again or review "
                "the transcript and send it as text."
            )
            audio_out = None
            if synthesize_audio:
                try:
                    audio_out = (tts_provider or get_tts_provider()).synthesize(
                        text=clarif_prompt,
                        language=preferred_language or stt_res.detected_language or "en",
                    )
                except ExternalServiceError:
                    audio_out = None
            return stt_res, True, clarif_prompt, None, audio_out

        effective_lang = preferred_language or stt_res.detected_language
        turn = AssistantOrchestrator.send_message(
            db,
            conversation_id=conversation_id,
            actor=actor,
            content=stt_res.text,
            llm_provider=llm_provider,
            preferred_language=effective_lang,
            speech_confidence=stt_res.confidence,
        )
        audio_out: SpeechSynthesisResult | None = None
        if synthesize_audio and get_voice_consent(db, actor).granted:
            _conv, _u, assistant_msg = turn
            try:
                audio_out = (tts_provider or get_tts_provider()).synthesize(
                    text=assistant_msg.content,
                    language=assistant_msg.detected_language,
                )
            except ExternalServiceError:
                audio_out = None
        return stt_res, stt_res.needs_clarification, None, turn, audio_out
