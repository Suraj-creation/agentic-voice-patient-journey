from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.exceptions import (
    ConflictError,
    ExternalServiceError,
    ForbiddenError,
    NotFoundError,
    ValidationDomainError,
)
from app.db.base import utc_now
from app.modules.ai_assistant.context_manager import ContextManager
from app.modules.ai_assistant.entities import ExtractedEntities, extract_entities_deterministic
from app.modules.ai_assistant.guardrails import (
    SYSTEM_PROMPT,
    check_medical_safety_route,
    get_insufficient_rag_message,
)
from app.modules.ai_assistant.intent import (
    AssistantIntent,
    detect_intent_deterministic,
    detect_language,
)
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
from app.modules.appointments.service import AppointmentService
from app.modules.auth.models import User, UserRole
from app.modules.journeys.models import JourneyStatus
from app.modules.journeys.service import JourneyService
from app.modules.patients.service import PatientService
from app.modules.rag.embeddings.base import EmbeddingProvider
from app.modules.rag.embeddings.factory import get_embedding_provider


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
    def get_messages(
        db: Session, *, conversation_id: UUID, actor: User
    ) -> list[AIMessage]:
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
            preview = "; ".join(
                f"{s['doctor_name']} at {s['scheduled_at']}" for s in slots[:4]
            )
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
                n
                for n in fu_info.get("notifications", [])
                if n.get("type") == "follow_up_reminder"
            ]
            rem_part = (
                f" Reminder status: {fu_notifs[0]['delivery_status']}."
                if fu_notifs
                else ""
            )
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
    ) -> tuple[AIConversation, AIMessage, AIMessage]:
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
            target_language = script_lang
            conv.language = target_language
            patient.preferred_language = target_language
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
                english_query_text = MockMultilingualProvider().translate(
                    content.strip(),
                    source_language=script_lang,
                    target_language="en",
                ).translated_text

        prior_messages = AssistantOrchestrator.get_messages(
            db, conversation_id=conv.id, actor=actor
        )
        history = [
            LLMMessage(role=m.sender.value, content=m.content) for m in prior_messages[-8:]
        ]

        context_summary = ContextManager.build_patient_context(
            db, actor=actor, journey_id=conv.journey_id
        )

        # Step 1: Intent detection & entity extraction (graceful fallback on API failure/timeout)
        try:
            analysis = llm_provider.analyze_turn(
                system_prompt=SYSTEM_PROMPT,
                history=history,
                user_message=english_query_text,
                context_summary=context_summary,
            )
            intent = analysis.intent
            entities = analysis.entities
        except ExternalServiceError:
            intent = detect_intent_deterministic(english_query_text)
            entities = extract_entities_deterministic(english_query_text)

        entities.detected_language = target_language

        user_msg = AIMessage(
            conversation_id=conv.id,
            sender=MessageSender.PATIENT,
            content=content.strip(),
            detected_language=target_language,
            intent=intent.value,
            extracted_entities_json=entities.model_dump(mode="json"),
        )
        db.add(user_msg)
        db.flush()

        # Step 2: Medical safety guardrail
        safety_reply = check_medical_safety_route(intent, target_language)
        if safety_reply is not None:
            assistant_msg = AIMessage(
                conversation_id=conv.id,
                sender=MessageSender.ASSISTANT,
                content=safety_reply,
                detected_language=target_language,
                intent=intent.value,
                extracted_entities_json=entities.model_dump(mode="json"),
                tool_results_json=[],
                safety_flagged=True,
            )
            db.add(assistant_msg)
            conv.updated_at = utc_now()
            db.commit()
            db.refresh(conv)
            db.refresh(user_msg)
            db.refresh(assistant_msg)
            return conv, user_msg, assistant_msg

        # Step 3: Execute controlled backend tools & RAG retrieval
        try:
            (
                draft_reply,
                tool_results,
                proposal_draft,
                skip_llm_rewrite,
                skip_translation,
            ) = AssistantOrchestrator._handle_intent_and_tools(
                db,
                actor=actor,
                conv=conv,
                intent=intent,
                entities=entities,
                context_summary=context_summary,
                user_text=content,
                english_query_text=english_query_text,
                target_language=target_language,
                embedding_provider=embedder,
            )
        except (ValidationError, ValidationDomainError) as exc:
            draft_reply = f"I could not process that request cleanly: {exc}"
            tool_results = []
            proposal_draft = None
            skip_llm_rewrite = False
            skip_translation = False

        # Step 4: LLM response generation & safe translation validation
        if skip_llm_rewrite:
            final_text = draft_reply
        else:
            try:
                final_text = llm_provider.generate_response(
                    system_prompt=SYSTEM_PROMPT,
                    history=history,
                    user_message=content,
                    language=target_language,
                    context_summary=context_summary,
                    tool_results=tool_results,
                    draft_reply=draft_reply,
                )
            except ExternalServiceError:
                final_text = draft_reply

        if target_language != "en" and not skip_translation and (
            isinstance(llm_provider, MockLLMProvider) or final_text == draft_reply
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
            intent=intent.value,
            extracted_entities_json=entities.model_dump(mode="json"),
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

        conv.updated_at = utc_now()
        db.commit()
        db.refresh(conv)
        db.refresh(user_msg)
        db.refresh(assistant_msg)
        return conv, user_msg, assistant_msg

    @staticmethod
    def confirm_proposal(
        db: Session, *, proposal_id: UUID, actor: User
    ) -> AIActionProposal:
        AssistantOrchestrator._ensure_patient_caller(actor)
        proposal = db.get(AIActionProposal, proposal_id)
        if proposal is None:
            raise NotFoundError("Action proposal not found.")
        if proposal.user_id != actor.id:
            raise ForbiddenError("You do not have permission to confirm this action.")
        if proposal.status != ProposalStatus.PENDING:
            raise ConflictError(
                f"Action proposal has already been processed (status: {proposal.status.value})."
            )

        expires_at = proposal.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= utc_now():
            proposal.status = ProposalStatus.EXPIRED
            db.commit()
            raise ValidationDomainError("This action proposal has expired; please request again.")

        try:
            if proposal.action_type == ProposalActionType.BOOK_APPOINTMENT:
                args = BookAppointmentArgs.model_validate(proposal.payload_json)
                result = AssistantToolkit.book_appointment(db, actor=actor, args=args)
            else:
                raise ValidationDomainError("Unsupported proposal action type.")
        except (ValidationError, ValidationDomainError, ConflictError) as exc:
            proposal.status = ProposalStatus.FAILED
            proposal.execution_result_json = {"error": str(exc)}
            db.commit()
            raise

        proposal.status = ProposalStatus.EXECUTED
        proposal.execution_result_json = result
        db.commit()
        db.refresh(proposal)
        return proposal

    @staticmethod
    def reject_proposal(
        db: Session, *, proposal_id: UUID, actor: User
    ) -> AIActionProposal:
        AssistantOrchestrator._ensure_patient_caller(actor)
        proposal = db.get(AIActionProposal, proposal_id)
        if proposal is None:
            raise NotFoundError("Action proposal not found.")
        if proposal.user_id != actor.id:
            raise ForbiddenError("You do not have permission to reject this action.")
        if proposal.status != ProposalStatus.PENDING:
            raise ConflictError(
                f"Action proposal has already been processed (status: {proposal.status.value})."
            )

        proposal.status = ProposalStatus.REJECTED
        db.commit()
        db.refresh(proposal)
        return proposal
