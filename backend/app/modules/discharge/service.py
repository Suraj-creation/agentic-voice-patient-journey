from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationDomainError
from app.db.base import utc_now
from app.modules.auth.models import User
from app.modules.discharge.models import Discharge, DischargeApprovalStatus
from app.modules.discharge.schemas import (
    DischargeApprovalRequest,
    DischargeCreate,
    LocalizedDischargeRead,
)
from app.modules.journeys.models import JourneyStage, JourneyTriggerSource, PatientJourney
from app.modules.journeys.service import JourneyService
from app.modules.notifications.models import NotificationType
from app.modules.notifications.service import NotificationService
from app.modules.queue.models import QueueEntry, QueueStatus
from app.modules.visits.models import Visit, VisitStatus
from app.modules.visits.service import VisitService


class DischargeService:
    """Domain service for drafting and policy-approved discharge instructions."""

    @staticmethod
    def create_discharge(
        db: Session, *, payload: DischargeCreate, actor: User | None = None
    ) -> Discharge:
        visit = db.get(Visit, payload.visit_id)
        if visit is None:
            raise NotFoundError("Visit not found.")
        if visit.status == VisitStatus.CANCELLED:
            raise ValidationDomainError("Cannot create discharge for a cancelled visit.")

        existing = db.scalar(select(Discharge).where(Discharge.visit_id == visit.id))
        if existing is not None:
            raise ConflictError("A discharge record already exists for this visit.")

        discharge = Discharge(
            visit_id=visit.id,
            approved_instructions=payload.approved_instructions.strip(),
            source_language=payload.source_language.lower(),
            approved_translations_json={},
            approval_status=DischargeApprovalStatus.DRAFT,
        )
        db.add(discharge)
        db.flush()

        # Policy: drafting discharge logs an audit event; stage advances only on staff approval
        if visit.journey_id is not None:
            journey = db.get(PatientJourney, visit.journey_id)
            if journey is not None:
                JourneyService.record_audit_event(
                    db,
                    journey=journey,
                    event_type="discharge_drafted",
                    trigger_source=JourneyTriggerSource.STAFF_ACTION,
                    actor=actor,
                    notes="Draft discharge instructions created; awaiting doctor/admin approval.",
                    metadata={"discharge_id": str(discharge.id), "visit_id": str(visit.id)},
                )
        db.commit()
        db.refresh(discharge)
        return discharge

    @staticmethod
    def approve_discharge(
        db: Session,
        *,
        discharge_id: UUID,
        staff_user: User,
        payload: DischargeApprovalRequest,
    ) -> Discharge:
        discharge = db.get(Discharge, discharge_id)
        if discharge is None:
            raise NotFoundError("Discharge record not found.")
        if payload.approval_status == DischargeApprovalStatus.DRAFT:
            raise ValidationDomainError("Approval decision must be 'approved' or 'rejected'.")

        if payload.approved_instructions is not None:
            discharge.approved_instructions = payload.approved_instructions.strip()
        if payload.approved_translations is not None:
            cleaned_translations = {
                lang.lower().strip(): text.strip()
                for lang, text in payload.approved_translations.items()
                if lang.strip() and text.strip()
            }
            discharge.approved_translations_json = cleaned_translations

        now = utc_now()
        discharge.approval_status = payload.approval_status
        discharge.approved_by_staff_id = staff_user.id
        discharge.approved_at = now

        visit = db.get(Visit, discharge.visit_id)
        if payload.approval_status == DischargeApprovalStatus.APPROVED and visit is not None:
            discharge.discharged_at = now
            visit.status = VisitStatus.DISCHARGED
            q_entry = db.scalar(select(QueueEntry).where(QueueEntry.visit_id == visit.id))
            if q_entry is not None and q_entry.status in {
                QueueStatus.WAITING,
                QueueStatus.CALLED,
                QueueStatus.SERVING,
            }:
                q_entry.status = QueueStatus.COMPLETED
            if visit.journey_id is not None:
                journey = db.get(PatientJourney, visit.journey_id)
                if journey is not None:
                    JourneyService.transition_stage(
                        db,
                        journey=journey,
                        target_stage=JourneyStage.DISCHARGE,
                        trigger_source=JourneyTriggerSource.STAFF_ACTION,
                        actor=staff_user,
                        event_type="discharge_approved",
                        notes="Discharge approved by authorised staff; journey moved to DISCHARGE.",
                        metadata={"discharge_id": str(discharge.id), "visit_id": str(visit.id)},
                    )
        elif (
            payload.approval_status == DischargeApprovalStatus.REJECTED
            and visit is not None
            and visit.journey_id is not None
        ):
            journey = db.get(PatientJourney, visit.journey_id)
            if journey is not None:
                JourneyService.record_audit_event(
                    db,
                    journey=journey,
                    event_type="discharge_rejected",
                    trigger_source=JourneyTriggerSource.STAFF_ACTION,
                    actor=staff_user,
                    notes="Discharge instructions rejected during clinical review.",
                    metadata={"discharge_id": str(discharge.id)},
                )

        if visit is not None and payload.approval_status == DischargeApprovalStatus.APPROVED:
            NotificationService.emit_for_patient(
                db,
                patient_id=visit.patient_id,
                notification_type=NotificationType.DISCHARGE_SUMMARY,
                message=(
                    "Your clinician-approved discharge summary and care instructions are now "
                    "available under Discharge Information."
                ),
                deliver_immediately=True,
            )

        db.commit()
        db.refresh(discharge)
        return discharge

    @staticmethod
    def list_discharges(db: Session) -> list[Discharge]:
        return list(db.scalars(select(Discharge).order_by(Discharge.created_at.desc())).all())

    @staticmethod
    def get_by_visit_for_actor(
        db: Session, *, visit_id: UUID, actor: User
    ) -> Discharge:
        visit = VisitService.get_for_actor(db, visit_id=visit_id, actor=actor)
        discharge = db.scalar(select(Discharge).where(Discharge.visit_id == visit.id))
        if discharge is None:
            raise NotFoundError("Discharge record not found for this visit.")
        return discharge

    @staticmethod
    def get_localized_by_visit_for_actor(
        db: Session,
        *,
        visit_id: UUID,
        actor: User,
        requested_language: str = "en",
    ) -> LocalizedDischargeRead:
        """Return discharge instructions strictly without auto-translating unapproved text."""
        discharge = DischargeService.get_by_visit_for_actor(
            db, visit_id=visit_id, actor=actor
        )
        req_lang = requested_language.lower().strip() or "en"
        src_lang = (discharge.source_language or "en").lower()
        is_clinically_approved = discharge.approval_status == DischargeApprovalStatus.APPROVED
        approved_map = discharge.approved_translations_json or {}

        notice_unapproved_translation = {
            "en": (
                "No clinician-approved translation is available for this language. "
                "Showing staff-approved source instructions verbatim; please consult "
                "hospital staff for an official medical translation."
            ),
            "hi": (
                "इस भाषा के लिए चिकित्सक द्वारा स्वीकृत अनुवाद उपलब्ध नहीं है। "
                "मूल स्वीकृत निर्देश दिखाए जा रहे हैं; आधिकारिक अनुवाद के लिए कृपया अस्पताल स्टाफ से संपर्क करें।"
            ),
            "kn": (
                "ಈ ಭಾಷೆಗೆ ವೈದ್ಯರು ಅನುಮೋದಿಸಿದ ಅನುವಾದ ಲಭ್ಯವಿಲ್ಲ. "
                "ಮೂಲ ಅನುಮೋದಿತ ಸೂಚನೆಗಳನ್ನು ತೋರಿಸಲಾಗುತ್ತಿದೆ; ಅಧಿಕೃತ ಅನುವಾದಕ್ಕಾಗಿ ದಯವಿಟ್ಟು ಆಸ್ಪತ್ರೆ ಸಿಬ್ಬಂದಿಯನ್ನು ಸಂಪರ್ಕಿಸಿ."
            ),
            "bn": (
                "এই ভাষার জন্য চিকিৎসক-অনুমোদিত অনুবাদ উপলব্ধ নয়। "
                "মূল অনুমোদিত নির্দেশাবলী দেখানো হচ্ছে; "
                "অনুমোদিত অনুবাদের জন্য অনুগ্রহ করে হাসপাতাল কর্মীদের সাথে যোগাযোগ করুন।"
            ),
        }

        if not is_clinically_approved:
            return LocalizedDischargeRead(
                discharge_id=discharge.id,
                visit_id=discharge.visit_id,
                approval_status=discharge.approval_status,
                is_clinically_approved=False,
                source_language=src_lang,
                requested_language=req_lang,
                translation_approved=False,
                instructions_text=discharge.approved_instructions,
                clinical_notice=(
                    "Discharge instructions are not yet clinically approved by an authorised "
                    "doctor and must not be acted upon or translated automatically."
                ),
                discharged_at=discharge.discharged_at,
                approved_at=discharge.approved_at,
            )

        if req_lang == src_lang:
            return LocalizedDischargeRead(
                discharge_id=discharge.id,
                visit_id=discharge.visit_id,
                approval_status=discharge.approval_status,
                is_clinically_approved=True,
                source_language=src_lang,
                requested_language=req_lang,
                translation_approved=True,
                instructions_text=discharge.approved_instructions,
                clinical_notice=None,
                discharged_at=discharge.discharged_at,
                approved_at=discharge.approved_at,
            )

        approved_translated = approved_map.get(req_lang)
        if approved_translated:
            return LocalizedDischargeRead(
                discharge_id=discharge.id,
                visit_id=discharge.visit_id,
                approval_status=discharge.approval_status,
                is_clinically_approved=True,
                source_language=src_lang,
                requested_language=req_lang,
                translation_approved=True,
                instructions_text=approved_translated,
                clinical_notice=None,
                discharged_at=discharge.discharged_at,
                approved_at=discharge.approved_at,
            )

        return LocalizedDischargeRead(
            discharge_id=discharge.id,
            visit_id=discharge.visit_id,
            approval_status=discharge.approval_status,
            is_clinically_approved=True,
            source_language=src_lang,
            requested_language=req_lang,
            translation_approved=False,
            instructions_text=discharge.approved_instructions,
            clinical_notice=notice_unapproved_translation.get(
                req_lang, notice_unapproved_translation["en"]
            ),
            discharged_at=discharge.discharged_at,
            approved_at=discharge.approved_at,
        )
