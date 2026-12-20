"""Plan independent reads and follow dependencies using the authenticated tool registry."""

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.agent import care_flows
from app.agent.entities import normalize_spoken_date_time, resolve_booking_entities
from app.agent.intent import AgentIntent, detect_agent_intent
from app.agent.locations import has_location_cue, is_navigation_request, location_reply
from app.agent.patient_requests import (
    asks_for_personal_report_status,
    named_report_test,
    requests_booking,
)
from app.agent.policies import ToolPermissionPolicy
from app.agent.triage import has_symptom_cue, modes_phrase
from app.core.hospital_time import format_hospital, to_hospital
from app.modules.navigation.service import destination, room_reference
from app.modules.rag.lexical import section_hint

# Split only at clause boundaries. Names, dates, message bodies and record lists stay intact.
_BOUNDARY = re.compile(
    r"(?:[?;\n]+|(?<!\bDr)\.\s+|(?:,|\band\b|\balso\b|\bthen\b|\bplus\b)\s+"
    r"(?=(?:(?:and|also|then|please)\s+)*(?:(?:until|at|by|till|from) )?"
    r"(?:where|what|which|when|who|how|can|do|is|are|"
    r"book|cancel|reschedule|register|message|send|request|check|tell|find|show|list|give|"
    r"download|print|does|will|any|i need|i want|my queue|my registration|my follow|"
    r"my appointments?|my bills?|my prescriptions?|my reports?|my lab|my test|my invoices?)\b))",
    re.I,
)
_AVAILABILITY = re.compile(
    r"\b(?:availability|available|open (?:times?|slots?)|slots?|free times?|"
    r"earliest (?:visit|appointment)|when can i see|next opening)\b",
    re.I,
)
_PROFILE = re.compile(
    r"\b(?:fees?|charges?|cost|experience|qualifications?|languages?|speaks?|"
    r"consultation modes?|video visits?)\b",
    re.I,
)
_PORTAL_HELP = re.compile(
    r"\b(?:how (?:can|do|should) i|where can i|how to)\s+(?:download|save|print|"
    r"use (?:the )?(?:map|voice)|find (?:my )?(?:pdf|download))\b",
    re.I,
)
_BOOK = re.compile(
    r"^(?:(?:please|can you|could you|i want to|i need to|i would like to)\s+)*"
    r"(?:book|schedule|reserve|make (?:me )?an appointment)\b",
    re.I,
)
_FILLER_PREFIX = re.compile(
    r"^(?:(?:okay|ok|oh|hello|great|no|well|so|um+|uh+|like)\b[\s,]+)+", re.I
)
_FRAGMENT = re.compile(
    r"(?:i have|my name|can you (?:also )?(?:tell me|do that(?: for me)?)|"
    r"could you (?:also )?tell me|can you help me|can you|could you|tell me|"
    r"okay|ok|oh|hello|great|good|no|yes|yeah)",
    re.I,
)
_ACTION = re.compile(
    r"^(?:please |can you |could you |i want to )*(?:reschedule|cancel|change|update|"
    r"register me|check me in|request a refill|refill|message|reply|send (?:a )?message)\b",
    re.I,
)
_REFERENT = re.compile(r"\b(?:she|he|they|her|him|their|that doctor|this doctor|there|it)\b", re.I)
_PERSONAL = re.compile(
    r"\b(?:my|mine|our|owe|unpaid|outstanding|released|download|show me|print|pdf|slips?)\b", re.I
)
_POLICY = re.compile(
    r"\b(?:hours?|timings?|policy|policies|visiting|parking|open|close|delivery|"
    r"documents? (?:do|are|needed|required)|prepare|preparation|insurance|cashless|refunds?|"
    r"payment methods?|grace period|cancellation|reimbursement)\b",
    re.I,
)
_READS = {
    AgentIntent.COMPLETE_REGISTRATION: ("Registration", "get_registration_status"),
    AgentIntent.CHECK_QUEUE_POSITION: ("Queue", "get_queue_position"),
    AgentIntent.SCHEDULE_FOLLOWUP: ("Follow-up", "get_followup_schedule"),
    AgentIntent.CHECK_NOTIFICATIONS: ("Reminders", "get_patient_notifications"),
    AgentIntent.EXPLAIN_DISCHARGE: ("Discharge", "retrieve_approved_discharge_instructions"),
    AgentIntent.READ_CARE_MESSAGES: ("Care team", "get_unread_care_messages"),
}
_RECORDS = {
    "lab": ("Test results", "get_released_lab_results", "orders"),
    "prescription": ("Prescriptions", "get_my_prescriptions", "prescriptions"),
    "invoice": ("Billing", "get_my_invoices", "invoices"),
    "appointment": ("Appointments", "get_patient_appointments", "appointments"),
}


@dataclass(frozen=True)
class Question:
    kind: str
    text: str


@dataclass
class Plan:
    questions: list[Question] = field(default_factory=list)
    booking: str | None = None


def _parts(text: str) -> list[str]:
    chunks = [
        re.sub(r"^(?:(?:and|also|then|plus) )+", "", s.strip(" ,.!?"), flags=re.I)
        for s in _BOUNDARY.split(normalize_spoken_date_time(text))
    ]
    parts = [_FILLER_PREFIX.sub("", chunk).strip(" ,.!?") for chunk in chunks]
    return [
        part
        for part in parts
        if part
        and not _FRAGMENT.fullmatch(part)
        and detect_agent_intent(part) != AgentIntent.SMALL_TALK
    ]


def _route(part: str, *, document_list: bool) -> list[str]:
    intent = detect_agent_intent(part)
    if intent == AgentIntent.MEDICAL_CONCERN:
        return ["clinical"]
    if asks_for_personal_report_status(part):
        return ["lab_status"]
    if requests_booking(part) or _BOOK.search(part) or _ACTION.search(part):
        return ["action"]
    if (
        re.search(r"\b(?:queue|ticket|position in line)\b", part, re.I)
        and "where" not in part.lower()
    ):
        return ["get_queue_position"]
    if room_reference(part) or is_navigation_request(part) or has_location_cue(part):
        return ["directions"]
    if re.search(r"\b(?:tell me about|profile of|details (?:for|about))\s+dr\.?\s", part, re.I):
        return ["doctor"]
    if (
        intent
        in {
            AgentIntent.REQUEST_REFILL,
            AgentIntent.REQUEST_CONSULTATION,
            AgentIntent.MESSAGE_CARE_TEAM,
            AgentIntent.UPDATE_PROFILE,
            AgentIntent.REGISTER_PATIENT,
            AgentIntent.CHECK_IN_VISIT,
            AgentIntent.CANCEL_APPOINTMENT,
            AgentIntent.RESCHEDULE_APPOINTMENT,
        }
        and not section_hint(part)
        and not _POLICY.search(part)
    ):
        return ["action"]
    if _AVAILABILITY.search(part) and not re.search(
        r"\b(?:parking|pharmacy|tests?|reports?|results?|wheelchair|rooms?|wi-fi)\b", part, re.I
    ):
        return ["slots"]
    if intent in _READS:
        return [_READS[intent][1]]
    if re.search(r"\b(?:journey|current stage|progress)\b", part, re.I):
        return ["get_patient_journey"]
    if section_hint(part):
        return ["policy"]
    if _POLICY.search(part) and not re.search(
        r"\bmy (?:bills?|invoice|prescription)\b", part, re.I
    ):
        return ["policy"]
    if re.search(
        r"\b(?:who|which (?:doctor|specialist))\b.*\b(?:pain|rash|fever|diabetes|migraine)\b",
        part,
        re.I,
    ):
        return ["triage"]
    if document_list or _PERSONAL.search(part) or care_flows.requests_all_documents(part):
        kinds = care_flows.record_kinds(part)
        if not (document_list or care_flows.requests_all_documents(part)) and not re.search(
            r"\b(?:reports?|results?)\b", part, re.I
        ):
            kinds = [k for k in kinds if k != "lab"]
        if kinds:
            return kinds
    if intent == AgentIntent.SYMPTOM_TRIAGE or has_symptom_cue(part):
        return ["triage"]
    if (
        intent == AgentIntent.FIND_DOCTOR
        or re.search(r"\bdr\.?\s", part, re.I)
        or _PROFILE.search(part)
    ):
        return ["doctor"]
    if intent == AgentIntent.CAPABILITIES:
        return ["capabilities"]
    if re.search(r"\b(?:confirm|approve|yes|go ahead)\b", part, re.I):
        return ["action"]
    return ["policy"]


def plan_questions(text: str) -> Plan | None:
    """Leave ordinary single requests and free-form messages to their existing workflow."""
    if ToolPermissionPolicy.classify_confirmation_reply(text) != "ambiguous":
        return None
    if re.match(
        r"^(?:please )?(?:message|tell (?:the|my)|reply|write to|send a message)\b",
        text.strip(),
        re.I,
    ):
        return None
    parts = _parts(text)
    download = bool(re.search(r"\b(?:download\w*|print\w*|pdfs?|save|copy|slips?)\b", text, re.I))
    if not parts:
        return None
    plan = Plan()
    seen = set()
    for part in parts:
        if is_navigation_request(part) and not room_reference(part):
            places = re.split(
                r"\s*(?:,|\band\b|\bthen\b)\s+(?=(?:the )?(?:pharmacy|lab\b|laboratory|"
                r"billing|registration|cardiology|radiology|emergency|cafeteria|insurance desk)\b)",
                part,
                flags=re.I,
            )
            if len(places) > 1:
                plan.questions.append(Question("directions", places[0]))
                plan.questions.extend(
                    Question("directions", f"Where is {place}") for place in places[1:]
                )
                continue
        if _PORTAL_HELP.search(part):
            part = (
                "patient portal downloading reports prescriptions invoices appointment slips"
                if download
                else part
            )
            plan.questions.append(Question("policy", part))
            continue
        for kind in _route(part, document_list=download):
            if kind in _RECORDS and kind in seen:
                continue
            seen.add(kind)
            plan.questions.append(Question(kind, part))
    if len(plan.questions) < 2:
        if not plan.questions:
            return None
        kind = plan.questions[0].kind
        if kind == "lab_status":
            return plan
        if _PORTAL_HELP.search(text):
            return plan
        if kind == "policy" and section_hint(text):
            return plan
        if kind in _RECORDS and download:
            return plan
        if kind == "slots" and re.search(r"\bdr\.?\s", text, re.I) and not _BOOK.search(text):
            return plan
        if kind == "doctor" and _PROFILE.search(text) and re.search(r"\bdr\.?\s", text, re.I):
            return plan
        return None
    actions = [q for q in plan.questions if q.kind == "action"]
    if len(actions) == len(plan.questions) and not any(
        _ACTION.search(q.text) or _BOOK.search(q.text) for q in actions
    ):
        return None
    if len(actions) == 1 and (_BOOK.search(actions[0].text) or requests_booking(actions[0].text)):
        plan.booking = actions[0].text
        plan.questions.remove(actions[0])
    if (
        not plan.booking
        and any(q.kind == "triage" for q in plan.questions)
        and all(
            q.kind in {"policy", "triage"}
            and (q.kind == "triage" or not section_hint(q.text) and not _POLICY.search(q.text))
            for q in plan.questions
        )
    ):
        return None
    return plan


@dataclass
class Answers:
    flow: care_flows.FlowContext
    stage: str | None
    limit: int
    doctors: list[dict[str, Any]] = field(default_factory=list)
    sections: list[str] = field(default_factory=list)
    partial: bool = False
    protected: bool = False
    service: str | None = None
    remaining: list[Question] = field(default_factory=list)
    offered: list[dict[str, Any]] = field(default_factory=list)

    def call(self, tool: str, **args: Any) -> dict[str, Any]:
        if len(self.flow.records) >= self.limit:
            raise BudgetReached
        entry = self.flow.call(tool, args)
        entry["section"] = len(self.sections) + 1
        if not entry["success"]:
            raise LookupUnavailable("This lookup failed. Please try this part again.")
        return entry["result"]

    def records(self, kind: str) -> str:
        _, tool, key = _RECORDS[kind]
        rows = self.call(tool)[key]
        if kind == "appointment":
            rows = [
                a
                for a in rows
                if a["status"] in {"confirmed", "pending"}
                and datetime.fromisoformat(a["scheduled_at"]) >= self.flow.now()
            ]
            self.flow.records[-1]["result"] = {"appointments": rows, "count": len(rows)}
        if not rows:
            return {
                "lab": "There are no released test results yet.",
                "prescription": "There are no prescriptions on file.",
                "invoice": "There are no invoices on file.",
                "appointment": "There are no upcoming appointments.",
            }[kind]
        first = rows[0]
        if kind == "lab":
            values = ", ".join(care_flows._result_line(r) for r in first["results"][:4])
            result = (
                f"{first['test_name']} — {values}."
                if values
                else f"{first['test_name']}. See the released report."
            )
        elif kind == "prescription":
            result = " ".join(
                f"{', '.join(care_flows._rx_item(i) for i in rx['items'])}. "
                f"Status is {rx['status'].replace('_', ' ')}."
                for rx in rows[:2]
            )
            if any(rx["status"] == "ready" for rx in rows):
                if pharmacy := destination(self.flow.ctx.db, "A-011"):
                    result += f" Collect at {pharmacy}."
        elif kind == "invoice":
            due = [r for r in rows if r["status"] in {"unpaid", "partially_paid"}]
            total = sum(r["patient_due"] for r in due)
            noun = "bill" if len(due) == 1 else "bills"
            result = f"You owe {total:,} rupees across {len(due)} outstanding {noun}."
            if due and (desk := destination(self.flow.ctx.db, "A-012")):
                result += f" Pay at {desk}."
        else:
            result = " ".join(
                f"{a['doctor_name'] or 'Your doctor'} on "
                f"{format_hospital(datetime.fromisoformat(a['scheduled_at']))}"
                f" ({a['status']})" + (f", {a['location']}" if a.get("location") else "") + "."
                for a in rows[:3]
            )
            self.doctors = [
                {
                    "doctor_id": first["doctor_id"],
                    "full_name": first["doctor_name"],
                    "room": first.get("location"),
                }
            ]
        return (
            result + " Use Download PDF on the record card."
            if kind != "appointment"
            else (result + " Use Download slip on the appointment card.")
        )

    def report_status(self, question: str) -> str:
        data = self.call("get_released_lab_results", include_pending=True)
        test = named_report_test(question)
        orders = data["orders"]
        pending = data.get("pending") or []
        if test:
            orders = [record for record in orders if test.lower() in record["test_name"].lower()]
            pending = [name for name in pending if test.lower() in name.lower()]
            self.flow.records[-1]["result"] = {**data, "orders": orders, "pending": pending}
        ready = [
            f"{record['test_name']} was released on {care_flows._fmt_date(record['released_at'])}."
            for record in orders
            if record.get("released_at")
        ]
        answer = []
        if ready:
            answer.append(" ".join(ready) + " You can download the PDFs below.")
        if pending:
            names = ", ".join(pending)
            answer.append(f"Still pending: {names}. The lab hasn't posted a release date.")
        return " ".join(answer) or (
            f"I don't see a {test} report or pending test in your account."
            if test
            else "You don't have any lab reports or pending tests on file."
        )

    def status(self, tool: str) -> str:
        data = self.call(tool)
        if tool == "get_queue_position" and data["found"]:
            return (
                f"Ticket {data['ticket_code']}. {data['position_ahead']} ahead. "
                f"Estimated wait is {data['estimated_wait_minutes']} minutes."
            )
        if tool == "get_followup_schedule":
            if not data["follow_ups"]:
                return "You have no follow-ups scheduled."
            return " ".join(
                f"{row['scheduled_date']} ({row['status']})." for row in data["follow_ups"][:3]
            )
        if tool == "get_patient_notifications":
            if not data["notifications"]:
                return "There are no reminders or notifications."
            return " ".join(n["message"] for n in data["notifications"][:3])
        if tool == "get_unread_care_messages":
            if not data["messages"]:
                return "You have no unread messages."
            return "\n".join(m["body"] for m in data["messages"][:3])
        if tool == "retrieve_approved_discharge_instructions":
            self.protected = True
            if data.get("is_clinically_approved"):
                return "\n".join(
                    filter(None, [data.get("clinical_notice"), data["instructions_text"]])
                )
        return data["summary"]

    def clinical_team(self, question: Question) -> str:
        text = question.text
        resolved = resolve_booking_entities(
            text, timezone_name=self.flow.timezone_name, reference_now=self.flow.now()
        )
        if question.kind == "triage" or (has_symptom_cue(text) and not resolved.doctor_name):
            self.doctors = self.call("match_symptoms_to_doctors", text=text)["doctors"][:1]
        elif resolved.doctor_name or resolved.department_or_specialisation:
            self.doctors = self.call(
                "lookup_doctor_profile",
                doctor_name=resolved.doctor_name,
                specialisation_or_department=resolved.department_or_specialisation,
            )["doctors"]
        if not self.doctors:
            raise LookupUnavailable("Please specify the doctor's name or department.")
        if question.kind == "doctor" and "modes" not in self.doctors[0]:
            self.doctors = self.call(
                "lookup_doctor_profile", doctor_name=self.doctors[0]["full_name"]
            )["doctors"]
            if not self.doctors:
                raise LookupUnavailable("I couldn't verify the doctor’s profile.")
        if question.kind == "slots":
            self.offered = []
            if not resolved.preferred_date:
                return "Which date should I check for " + self.doctors[0]["full_name"] + "?"
            day = resolved.preferred_date.isoformat()
            if len(self.doctors) > 1 and (
                resolved.doctor_name or len({d["department_id"] for d in self.doctors}) > 1
            ):
                return "Which doctor do you mean? " + ", ".join(
                    d["full_name"] for d in self.doctors
                )
            args = (
                {"doctor_id": self.doctors[0]["doctor_id"]}
                if len(self.doctors) == 1
                else {"department_id": self.doctors[0]["department_id"]}
            )
            slots = self.call("check_available_slots", target_date=day, **args)["slots"]
            available = []
            matching = []
            for slot in sorted(slots, key=lambda item: item["scheduled_at"]):
                local = to_hospital(datetime.fromisoformat(slot["scheduled_at"]))
                label = local.strftime("%H:%M")
                if resolved.time_window and not (
                    resolved.time_window[0] <= label < resolved.time_window[1]
                ):
                    continue
                if resolved.preferred_time and label != resolved.preferred_time:
                    continue
                available.append(
                    label if len(self.doctors) == 1 else f"{slot['doctor_name']} at {label}"
                )
                matching.append(slot)
            if not available:
                return f"No matching open times on {day}."
            if len(self.doctors) == 1:
                self.offered = matching[:6]
            more = f" and {len(available) - 6} more" if len(available) > 6 else ""
            who = self.doctors[0]["full_name"] if len(self.doctors) == 1 else "Doctors"
            times = ", ".join(available[:6])
            return f"{who} · {day} in hospital time — {times}{more}."
        if question.kind == "doctor" and _PROFILE.search(text):
            return "\n".join(self.describe(d, text) for d in self.doctors)
        return "\n".join(self.describe(d) for d in self.doctors)

    @staticmethod
    def describe(doctor: dict[str, Any], request: str = "") -> str:
        if request and not re.search(r"\b(?:about|profile|details)\b", request, re.I):
            facts = []
            if re.search(r"\b(?:fees?|charges?|cost)\b", request, re.I):
                fee = doctor.get("consultation_fee")
                facts.append(
                    f"Consultation fee is {fee} rupees."
                    if fee is not None
                    else "The consultation fee is unavailable."
                )
            if re.search(r"\b(?:speaks?|languages?)\b", request, re.I):
                languages = ", ".join(doctor.get("languages") or [])
                facts.append(
                    f"Languages include {languages}." if languages else "Languages are unavailable."
                )
            if facts and not re.search(r"qualifications?|experience|modes?|video", request, re.I):
                return doctor["full_name"] + ". " + " ".join(facts)
        details = [
            doctor["full_name"],
            doctor.get("department_name"),
            doctor.get("room") or doctor.get("floor_location"),
            doctor.get("qualifications"),
        ]
        if doctor.get("years_experience"):
            details.append(f"{doctor['years_experience']} years of experience")
        if doctor.get("languages"):
            details.append(", ".join(doctor["languages"]))
        if doctor.get("consultation_fee") is not None:
            details.append(f"{doctor['consultation_fee']} rupees")
        if doctor.get("modes"):
            details.append(modes_phrase(doctor["modes"]))
        return " · ".join(str(d) for d in details if d)

    def knowledge(self, question: Question) -> str:
        text = question.text
        service = re.search(
            r"\b(?:pharmacy|cafeteria|laboratory|lab|registration|billing|ICU|NICU|parking)\b",
            text,
            re.I,
        )
        if service:
            self.service = service[0]
        elif self.service and re.search(r"\b(?:it|there|its)\b", text, re.I):
            text = re.sub(r"\b(?:it|there|its)\b", self.service, text, flags=re.I)
        if question.kind == "directions":
            resolved = resolve_booking_entities(text, reference_now=self.flow.now())
            if resolved.doctor_name:
                self.doctors = self.call("lookup_doctor_profile", doctor_name=resolved.doctor_name)[
                    "doctors"
                ]
            if _REFERENT.search(text) and self.doctors and not room_reference(text):
                rooms = [d.get("room") for d in self.doctors if d.get("room")]
                if rooms and not re.search(
                    r"\b(?:lab|pharmacy|billing|registration|check.in)\b", text, re.I
                ):
                    text = f"Where is {rooms[0]}?" if len(rooms) == 1 else text
            reply = location_reply(
                self.flow.ctx.db, text, patient_id=self.flow.patient.id, stage=self.stage
            )
            if reply:
                code = room_reference(reply)
                query = (
                    f"Room {code[0]}-{code[1]}"
                    if code and code[0] and "more than one block" not in reply
                    else text
                )
                self.call("search_hospital_faq", query=query)
                return reply
        data = self.call("search_hospital_faq", query=text, top_k=1)
        if not data["sufficient_evidence"]:
            raise LookupUnavailable("I couldn't verify this from hospital information.")
        return data["citations"][0]["snippet"]

    def answer(self, question: Question) -> tuple[str, str]:
        kind = question.kind
        if kind == "lab_status":
            return "Test results", self.report_status(question.text)
        if kind in _RECORDS:
            return _RECORDS[kind][0], self.records(kind)
        if kind in {"doctor", "triage", "slots"}:
            label = "Open times" if kind == "slots" else "Doctor and department"
            return label, self.clinical_team(question)
        if kind in {"directions", "policy"}:
            return (
                "Directions" if kind == "directions" else "Hospital information",
                self.knowledge(question),
            )
        if kind == "action":
            self.partial = True
            return (
                "",
                "Tell me which action you'd like to do first.",
            )
        if kind == "clinical":
            self.partial = True
            return (
                "Clinical question",
                "A clinician needs to advise you. I can help contact your care team.",
            )
        if kind == "capabilities":
            return "How I can help", care_flows.CAPABILITIES_TEXT
        label = next((name for name, tool in _READS.values() if tool == kind), "Journey")
        return label, self.status(kind)

    def run(self, plan: Plan) -> str:
        for index, question in enumerate(plan.questions):
            try:
                _, answer = self.answer(question)
            except BudgetReached:
                self.remaining = plan.questions[index:]
                self.partial = True
                self.sections.append(
                    f"I have {len(self.remaining)} more parts to check. Say “continue” to see them."
                )
                break
            except LookupUnavailable as error:
                self.partial = True
                answer = str(error)
                if plan.questions[index + 1 :] and not re.search(
                    r"\b(?:what|where|when|which|how|who)\b", question.text, re.I
                ):
                    continue
            if answer and answer not in self.sections:
                self.sections.append(answer)
        return "\n\n".join(self.sections)


class LookupUnavailable(Exception):
    """A bounded read could not resolve this section. Other independent reads may proceed."""


class BudgetReached(Exception):
    """The next lookup belongs in the following turn."""
