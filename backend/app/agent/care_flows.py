# ruff: noqa: E501
"""Voice-first care coordination dialogues.

Every flow is short-turn slot filling that ends in a read-back and an explicit yes before any
write. Writes only go through registered tools with explicit_approval_granted, and every success
message is built from the tool result. Flow state is a small JSON dict persisted by the agent in
`entities["_flow"]` between turns; it never grants approval by itself.

Flow dict: {"type": str, "step": str, "data": dict, "ts": iso8601 utc}
"""

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from app.agent.entities import resolve_booking_entities
from app.agent.intent import AgentIntent
from app.agent.policies import ToolPermissionPolicy
from app.agent.tool_registry import AgentToolRegistry, ToolExecutionContext
from app.agent.triage import doctor_blurb, modes_phrase, triage_reply
from app.core.hospital_time import as_utc, hospital_local_to_utc, to_hospital
from app.modules.navigation.service import appointment_directions, destination
from app.modules.patients.service import PatientService

FLOW_TTL = timedelta(minutes=30)
MULTI_STEP_FLOWS = {"register", "consult", "message", "reply", "refill"}
OFFER_FLOWS = {
    "triage_offer",
    "read_offer",
    "reply_offer",
    "results_offer",
    "refill_offer",
    "frontdesk_offer",
    "billing_offer",
}

QUEUE_LABEL = {
    "nursing": "nursing team",
    "pharmacy": "pharmacy team",
    "lab": "lab team",
    "billing": "billing team",
    "front_desk": "front desk",
    "doctor": "doctor",
}
_QUEUE_WORDS: tuple[tuple[str, str], ...] = (
    ("nurs", "nursing"),
    ("pharmac", "pharmacy"),
    ("medicine", "pharmacy"),
    ("lab", "lab"),
    ("billing", "billing"),
    ("bill", "billing"),
    ("insurance", "billing"),
    ("front desk", "front_desk"),
    ("frontdesk", "front_desk"),
    ("reception", "front_desk"),
    ("help desk", "front_desk"),
    ("doctor", "doctor"),
    ("dr.", "doctor"),
    ("dr ", "doctor"),
)


# ---- plumbing ------------------------------------------------------------------------------


def yes_no(text: str, speech_confidence: float | None = None) -> str:
    return ToolPermissionPolicy.classify_confirmation_reply(
        text, speech_confidence=speech_confidence
    )


@dataclass
class FlowContext:
    registry: AgentToolRegistry
    ctx: ToolExecutionContext
    text: str
    speech_confidence: float | None = None
    timezone_name: str = "Asia/Kolkata"
    reference_now: datetime | None = None
    records: list[dict[str, Any]] = field(default_factory=list)
    activities: list[str] = field(default_factory=list)

    def call(self, name: str, args: dict[str, Any] | None = None, *, approved: bool = False):
        exec_ctx = self.ctx.model_copy(update={"explicit_approval_granted": approved})
        res = self.registry.execute(
            name, raw_args=args or {}, ctx=exec_ctx, raise_on_forbidden=True
        )
        entry = {
            "tool": name,
            "elapsed_ms": res.elapsed_ms,
            "success": res.success,
            "summary": res.summary,
            "result": res.data,
            "error": res.error,
            "error_type": res.error_type,
        }
        self.records.append(entry)
        if res.activity_label and res.activity_label not in self.activities:
            self.activities.append(res.activity_label)
        return entry

    def yes_no(self, text: str | None = None) -> str:
        return yes_no(text or self.text, self.speech_confidence)

    def now(self) -> datetime:
        return as_utc(self.reference_now) if self.reference_now else datetime.now(timezone.utc)

    @property
    def patient(self):
        return PatientService.get_for_user(self.ctx.db, user_id=self.ctx.actor.id)


@dataclass
class FlowResult:
    reply: str
    flow: dict[str, Any] | None = None
    entities_update: dict[str, Any] = field(default_factory=dict)
    switch_intent: AgentIntent | None = None
    safety_flagged: bool = False


def new_flow(kind: str, step: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "type": kind,
        "step": step,
        "data": data or {},
        "ts": datetime.now(timezone.utc).isoformat(),
    }


def live_flow(flow: Any, now: datetime | None = None) -> dict[str, Any] | None:
    """Return the flow if it is well formed and not expired, else None."""
    if not isinstance(flow, dict) or not flow.get("type"):
        return None
    try:
        ts = datetime.fromisoformat(str(flow.get("ts")))
    except ValueError:
        return None
    if (now or datetime.now(timezone.utc)) - as_utc(ts) > FLOW_TTL:
        return None
    return flow


def flow_intent(flow: dict[str, Any]) -> AgentIntent:
    return {
        "register": AgentIntent.REGISTER_PATIENT,
        "consult": AgentIntent.REQUEST_CONSULTATION,
        "message": AgentIntent.MESSAGE_CARE_TEAM,
        "reply": AgentIntent.REPLY_CARE_MESSAGE,
        "refill": AgentIntent.REQUEST_REFILL,
        "triage_offer": AgentIntent.SYMPTOM_TRIAGE,
        "read_offer": AgentIntent.READ_CARE_MESSAGES,
        "reply_offer": AgentIntent.REPLY_CARE_MESSAGE,
        "results_offer": AgentIntent.MESSAGE_CARE_TEAM,
        "refill_offer": AgentIntent.REQUEST_REFILL,
        "frontdesk_offer": AgentIntent.MESSAGE_CARE_TEAM,
        "billing_offer": AgentIntent.BILLING_QUERY,
    }.get(str(flow["type"]), AgentIntent.GENERAL_GUIDANCE)


def in_confirmation_step(flow: dict[str, Any] | None) -> bool:
    return bool(flow and flow.get("step") in {"confirm", "consent"})


_CANCEL_RE = re.compile(
    r"^(no\b|nope|never ?mind|cancel|stop|forget it|leave it|not now|skip)|"
    r"\b(never ?mind|forget it|cancel (that|this|it)|stop this|don'?t (send|submit|do) (it|that))\b",
    re.IGNORECASE,
)
_YES_RE = re.compile(r"^(yes|yeah|yep|sure|please do|do it|go ahead|ok|okay|right|correct)\b", re.I)


_HARD_CANCEL_RE = re.compile(
    r"\b(never ?mind|forget it|cancel (that|this|it)|^cancel\b|stop (this|that|it)|leave it|not now)\b",
    re.IGNORECASE,
)


def hard_cancel(text: str) -> bool:
    """Unambiguous abandon request; a bare 'no' is a valid answer inside many steps."""
    return bool(_HARD_CANCEL_RE.search(text.strip().lower()))


def wants_cancel(text: str) -> bool:
    return bool(_CANCEL_RE.search(text.strip().lower()))


def _title(name: str) -> str:
    return " ".join(w[:1].upper() + w[1:].lower() for w in name.split())


def short_doctor(full_name: str) -> str:
    parts = full_name.replace("Dr.", "").replace("Dr", "").split()
    return f"Dr. {parts[-1]}" if parts else "the doctor"


def _fmt_date(iso: str | None) -> str:
    if not iso:
        return ""
    dt = to_hospital(datetime.fromisoformat(iso.replace("Z", "+00:00")))
    return f"{dt.day} {dt:%B}"


def _fmt_when(dt_utc: datetime) -> str:
    dt = to_hospital(dt_utc)
    return f"{dt:%A}, {dt.day} {dt:%B} at {dt.strftime('%I:%M %p').lstrip('0')}"


def _err(entry: dict[str, Any]) -> str:
    return str(entry.get("error") or "something went wrong")


def _clip(text: str, n: int = 500) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "..."


# ---- text parsing helpers ------------------------------------------------------------------

_DIGIT_WORDS = {
    "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}  # fmt: skip


def parse_phone(text: str) -> str | None:
    spoken = re.sub(
        r"\b(" + "|".join(_DIGIT_WORDS) + r")\b",
        lambda m: _DIGIT_WORDS[m.group(1).lower()],
        text,
        flags=re.IGNORECASE,
    )
    digits = re.sub(r"\D", "", spoken)
    if 10 <= len(digits) <= 13:
        return ("+" if spoken.strip().startswith("+") else "") + digits
    return None


_REL_RE = re.compile(
    r"\b(wife|husband|mother|mom|father|dad|son|daughter|brother|sister|friend|partner|"
    r"uncle|aunt|cousin|spouse|parent|guardian)\b",
    re.IGNORECASE,
)
_NAME_NOISE = {
    "its", "it's", "it", "is", "my", "name", "their", "his", "her", "call", "contact", "number",
    "phone", "and", "the", "please", "can", "be", "emergency", "person", "mobile", "no", "uh",
    "um", "umm", "okay", "ok", "yes", "so", "should", "you", "of",
}  # fmt: skip


def parse_person_name(text: str) -> str | None:
    cut = re.split(r"\d|\bphone\b|\bnumber\b|\bmobile\b|\bcontact no", text, flags=re.I)[0]
    tokens = [
        t
        for t in re.findall(r"[A-Za-z][A-Za-z.'-]*", cut)
        if t.lower() not in _NAME_NOISE and not _REL_RE.fullmatch(t)
    ]
    tokens = tokens[:4]
    return _title(" ".join(tokens)) if tokens and len(" ".join(tokens)) >= 2 else None


def parse_mode(text: str) -> str | None:
    low = text.lower()
    if re.search(r"in[- ]person|in person|physical|clinic|visit the hospital|come in", low):
        return "in_person"
    if re.search(r"video|online|virtual|zoom|internet|webcam", low):
        return "video"
    if re.search(r"phone|call|audio|voice|telephone", low):
        return "phone"
    return None


def _queue_from(text: str) -> str | None:
    low = text.lower()
    best: tuple[int, str] | None = None
    for kw, q in _QUEUE_WORDS:
        i = low.find(kw)
        if i >= 0 and (best is None or i < best[0]):
            best = (i, q)
    return best[1] if best else None


def names_recipient(text: str) -> bool:
    """The turn names who the message is for: a care team, or 'my doctor'."""
    return bool(_RECIPIENT_RE.search(text))


_RECIPIENT_RE = re.compile(
    r"\b(nurs\w*|pharmac\w*|lab|laboratory|billing|insurance|front ?desk|reception\w*|"
    r"help desk|my doctor)\b",
    re.IGNORECASE,
)


_BODY_RE = re.compile(
    r"(?:\bthat\b|\bsaying\b|\bto say\b|\bto tell (?:them|him|her)\b|\babout\b|\bwhether\b|:|—|\bask(?:ing)? (?:them|him|her)\b)\s*(.+)$",
    re.IGNORECASE,
)


def parse_message_body(text: str) -> str | None:
    m = _BODY_RE.search(text.strip())
    body = m.group(1).strip(" .") if m else ""
    return body if len(body) >= 4 else None


def _past(dt: datetime | None, now: datetime) -> bool:
    return dt is not None and dt <= now


def parse_preferred_time(text: str, fc: FlowContext) -> tuple[bool, datetime | None, str | None]:
    """(understood, utc instant or None, spoken label or None)."""
    low = text.lower()
    if re.search(
        r"any ?time|no preference|whenever|soonest|earliest|asap|as soon as|don'?t mind", low
    ):
        return True, None, "any time that suits the doctor"
    ent = resolve_booking_entities(
        text, timezone_name=fc.timezone_name, reference_now=fc.reference_now
    )
    if not (ent.preferred_date or ent.preferred_time or ent.time_window):
        return False, None, None
    today = to_hospital(fc.now()).date()
    day: date = ent.preferred_date or today
    if ent.preferred_time:
        hh, mm = (int(x) for x in ent.preferred_time.split(":"))
        at = time(hh, mm)
        label_time = f"around {datetime.combine(day, at):%I:%M %p}".replace(" 0", " ")
    else:
        start = ent.time_window[0] if ent.time_window else "10:00"
        at = time(int(start[:2]), int(start[3:]))
        label_time = None
        for word in ("morning", "afternoon", "evening"):
            if word in low:
                label_time = f"in the {word}"
    instant = hospital_local_to_utc(day, at)
    if ent.preferred_date is None and instant <= fc.now():
        day = today + timedelta(days=1)
        instant = hospital_local_to_utc(day, at)
    label_day = (
        "today"
        if day == today
        else "tomorrow"
        if day == today + timedelta(days=1)
        else (f"{day:%A}, {day.day} {day:%B}")
    )
    return True, instant, f"{label_day} {label_time or ''}".strip()


def parse_name_claim(text: str) -> str | None:
    """A name the patient wants to register under ('with name RAM', 'my name is ...')."""
    m = re.search(
        r"(?:\bname\s+(?:is\s+|as\s+)?|\bregister\s+(?:me\s+)?as\s+)"
        r"([A-Za-z][A-Za-z.'-]*(?:\s+[A-Za-z][A-Za-z.'-]*){0,2})",
        text,
        re.IGNORECASE,
    )
    if not m:
        return None
    tokens = []
    for t in m.group(1).split():
        if t.lower() in {"and", "please", "for", "because", "to", "so", "but", "with", "i"}:
            break
        tokens.append(t)
    return _title(" ".join(tokens)) if tokens else None


# ---- reply texts ---------------------------------------------------------------------------

CAPABILITIES_TEXT = (
    "I can book, reschedule or cancel appointments, register you at the hospital, and find the "
    "right specialist for a symptom. I can set up a video or phone consult with a doctor, or send "
    "a message to the nurses, pharmacy, lab, billing or front desk and tell you when they reply. "
    "I can read your released test results, show your prescriptions and request refills, explain "
    "your bills and how to pay, check your visit and queue status, discharge and follow-ups, and "
    "answer questions about the hospital. What would you like to start with?"
)


NOT_SURE_TEXT = (
    "I am not sure I can help with that one. I can book appointments, find the right doctor for "
    "a symptom, message your care team, or read your results and bills. "
    "Would you like one of those, or shall I send your question to the front desk?"
)


def small_talk_reply(text: str, flow_hint: str | None = None) -> str:
    low = text.lower()
    if flow_hint is None and low.strip(" .!") in {
        "yes",
        "yeah",
        "yep",
        "no",
        "nope",
        "ok",
        "okay",
        "sure",
    }:
        return "Okay. Is there anything else I can help you with?"
    if flow_hint:
        lead = "You are welcome." if re.search(r"thank", low) else "Take your time."
        return f"{lead} {flow_hint}"
    if re.search(r"thank|thanks", low):
        return "You are welcome. Is there anything else I can help you with?"
    if re.search(r"\b(bye|goodbye)\b", low):
        return "Take care. I am here whenever you need me."
    if re.search(r"\b(hi|hello|hey|namaste|hola|good (morning|afternoon|evening))\b", low):
        return "Hello! I can help with appointments, doctors, messages to your care team, results, and more. What would you like to do?"
    return "Take your time. What would you like help with?"


# ---- symptom triage ------------------------------------------------------------------------


def doctor_dict(d: dict[str, Any]) -> dict[str, Any]:
    keep = (
        "doctor_id full_name specialisation department_name floor_location room "
        "qualifications years_experience modes matched_terms bio"
    ).split()
    return {k: d.get(k) for k in keep}


def triage(fc: FlowContext, symptom_text: str) -> FlowResult:
    entry = fc.call("match_symptoms_to_doctors", {"text": symptom_text})
    docs = [doctor_dict(d) for d in (entry.get("result") or {}).get("doctors", [])]
    if entry["success"] and docs:
        reply = triage_reply(symptom_text, docs)
        flow = new_flow("triage_offer", "offer", {"doctors": docs, "symptom": symptom_text[:200]})
        return FlowResult(reply, flow)
    fb = fc.call("lookup_doctor_profile", {"specialisation_or_department": "General Medicine"})
    docs = [doctor_dict(d) for d in (fb.get("result") or {}).get("doctors", [])]
    tail = " If it is severe, sudden or getting worse, please go to Emergency or call 112."
    if not docs:
        return FlowResult(
            "I could not match that to a specialty. I can search our doctors by name or department, "
            "or send your question to the front desk. Which would you like?" + tail
        )
    top = docs[0]
    where = top.get("room") or top.get("floor_location") or "our OPD"
    reply = (
        "I could not match that to one specialty, but General Medicine is a good first stop. "
        f"{doctor_blurb(top)} sees patients in {where}. "
        f"Shall I check {top['full_name']}'s open times?{tail}"
    )
    return FlowResult(
        reply, new_flow("triage_offer", "offer", {"doctors": docs, "symptom": symptom_text[:200]})
    )


def triage_offer_decision(
    flow: dict[str, Any], text: str, speech_confidence: float | None = None
) -> dict[str, Any] | None:
    """Interpret the answer to 'check open times, or a video consult?'."""
    docs = flow["data"].get("doctors") or []
    if not docs:
        return None
    low = text.lower()
    named = resolve_booking_entities(text).doctor_name
    if named and not any(
        t in d["full_name"].lower()
        for d in docs
        for t in re.findall(r"[a-z]{3,}", named.lower())
        if t != "doctor"
    ):
        return None  # a different doctor was asked for: not an answer to our offer
    chosen = docs[0]
    for d in docs[1:]:
        toks = [t for t in re.findall(r"[a-z]{3,}", d["full_name"].lower()) if t != "doctor"]
        if any(re.search(rf"\b{t}\b", low) for t in toks):
            chosen = d
    mode = parse_mode(text)
    if mode in {"video", "phone"} or re.search(r"\b(consult|talk|speak)\b", low):
        return {
            "action": "consult",
            "doctor": chosen,
            "mode": mode if mode != "in_person" else None,
        }
    verdict = yes_no(text, speech_confidence)
    if verdict == "reject":
        return {"action": "decline"}
    if (
        verdict == "confirm"
        or re.search(r"\b(open times?|times?|slots?|book|appointment|availab\w+|check|see)\b", low)
        or _YES_RE.match(low)
    ):
        return {"action": "book", "doctor": chosen}
    return None


# ---- consult -------------------------------------------------------------------------------


def _consult_prompt(data: dict[str, Any]) -> tuple[str, str]:
    doc = data["doctor"]
    if not data.get("mode") and len(doc["modes"]) == 1:
        data["mode"] = doc["modes"][0]
    if not data.get("mode"):
        return "mode", (
            f"{doc['full_name']} offers {modes_phrase(doc['modes'])} consults. "
            "Which would you prefer?"
        )
    if "time_label" not in data:
        return "time", "When would suit you? For example, tomorrow evening, or any time."
    if not data.get("topic"):
        return "topic", "What would you like to discuss, in a few words?"
    mode_word = {"video": "video", "phone": "phone", "in_person": "in-person"}[data["mode"]]
    return "confirm", (
        f"I will send {doc['full_name']} a {mode_word} consult request for "
        f"{data['time_label']}, about {data['topic'].rstrip('?.! ')}. Shall I send it?"
    )


def _ingest_consult(data: dict[str, Any], step: str, text: str, fc: FlowContext) -> str | None:
    """Pull slots out of the utterance. Returns a reply to give instead, if one is needed."""
    doc = data["doctor"]
    mode = parse_mode(text)
    if mode:
        if mode not in doc["modes"]:
            data.pop("mode", None)
            return (
                f"{doc['full_name']} does not offer {mode.replace('_', '-')} consults. "
                f"They offer {modes_phrase(doc['modes'])}. Which would you prefer?"
            )
        data["mode"] = mode
    if step == "time" or "time_label" not in data:
        ok, instant, label = parse_preferred_time(text, fc)
        if ok and instant is not None and instant <= fc.now():
            return "That time has already passed. Please give me a later day or time."
        if ok:
            data["preferred_time"] = instant.isoformat() if instant else None
            data["time_label"] = label
        elif step == "time":
            if data.get("time_retry"):
                data["preferred_time"] = None
                data["time_label"] = f"the time you mentioned ({_clip(text, 60)})"
            else:
                data["time_retry"] = True
                return "I did not catch the time. You can say, for example, tomorrow at 4 PM, or any time."
    m = re.search(r"\b(?:about|regarding|concerning)\b\s+(.+)$", text, re.I)
    if m and len(m.group(1).strip()) >= 3:
        data["topic"] = _clip(m.group(1).strip(" ."), 150)
    elif step == "topic" and len(re.findall(r"\w+", text)) >= 1:
        data["topic"] = _clip(text.strip(" ."), 150)
    return None


def _consult_create(fc: FlowContext, data: dict[str, Any]) -> FlowResult:
    doc = data["doctor"]
    mode = data["mode"]
    note = f"Preferred time: {data['time_label']}."
    entry = fc.call(
        "create_care_task",
        {
            "queue": "doctor",
            "kind": "consult",
            "subject": f"{mode.replace('_', ' ').title()} consult request: {data['topic']}"[:200],
            "message": f"{data['topic']}. {note}",
            "assigned_doctor_id": doc["doctor_id"],
            "consult_mode": mode,
            "preferred_time": data.get("preferred_time"),
        },
        approved=True,
    )
    if not entry["success"]:
        return FlowResult(f"I could not send that request: {_err(entry)}.")
    res = entry["result"]
    who = res.get("doctor_name") or doc["full_name"]
    extra = {
        "video": " Your video link is ready under Messages; the doctor will confirm the time first.",
        "phone": " The doctor will confirm a time for the phone call here.",
        "in_person": " The doctor will confirm the visit here.",
    }.get(res.get("consult_mode") or mode, "")
    if (res.get("consult_mode") or mode) == "in_person":
        extra += appointment_directions(fc.ctx.db, doc["doctor_id"])
    return FlowResult(
        f"Request sent to {who}. {short_doctor(who)} will reply here, and I will let you know as "
        f"soon as there is a response.{extra}"
    )


def consult(
    fc: FlowContext,
    flow: dict[str, Any] | None,
    entities: dict[str, Any],
    *,
    seed: dict[str, Any] | None = None,
) -> FlowResult:
    text = fc.text
    if flow is None or flow["type"] != "consult":
        flow = new_flow("consult", "doctor", seed or {})
    data: dict[str, Any] = flow["data"]
    step = flow["step"]

    if step == "confirm":
        verdict = fc.yes_no()
        if verdict == "confirm":
            return _consult_create(fc, data)
        if verdict == "reject" or wants_cancel(text):
            return FlowResult("Okay, I have not sent anything.")
        before = dict(data)
        reply = _ingest_consult(data, "edit", text, fc)
        if reply:
            return FlowResult(reply, {**flow, "step": "mode" if not data.get("mode") else "time"})
        if data == before:
            return FlowResult(
                "I have not sent anything yet. Please say yes to send the request, or no to cancel.",
                flow,
            )
        step, prompt = _consult_prompt(data)
        return FlowResult(prompt, {**flow, "step": step, "data": data})

    if step in {"doctor", "choose_doctor"}:
        if not data.get("doctor"):
            resolved = _resolve_consult_doctor(fc, flow, data, entities)
            if resolved is not None:
                return resolved
        data.pop("candidates", None)
        reply = _ingest_consult(data, "doctor", text, fc)
        if reply:
            return FlowResult(
                reply, new_flow("consult", "time" if data.get("mode") else "mode", data)
            )
        nstep, prompt = _consult_prompt(data)
        if nstep != "mode":
            prompt = f"Sure, I can set up a consult with {data['doctor']['full_name']}. {prompt}"
        return FlowResult(prompt, new_flow("consult", nstep, data))

    reply = _ingest_consult(data, step, text, fc)
    if reply:
        return FlowResult(reply, {**flow, "data": data})
    nstep, prompt = _consult_prompt(data)
    if nstep == step and step != "confirm":
        # The slot for this step was not filled by the answer; re-ask once more simply.
        prompt = {
            "mode": "Sorry, would you like video, phone or in-person?",
            "topic": "Could you tell me briefly what the consult is about?",
            "time": prompt,
        }.get(step, prompt)
    return FlowResult(prompt, new_flow("consult", nstep, data))


def _resolve_consult_doctor(
    fc: FlowContext, flow: dict[str, Any], data: dict[str, Any], entities: dict[str, Any]
) -> FlowResult | None:
    """Fill data['doctor']; return a FlowResult when the patient must answer something first."""
    text = fc.text
    cands = data.get("candidates")
    if flow["step"] == "choose_doctor" and cands:
        pick = _pick_by_name(cands, text)
        if pick is None:
            names = " or ".join(c["full_name"] for c in cands)
            return FlowResult(f"Sorry, which one: {names}?", flow)
        data["doctor"] = pick
        return None
    args: dict[str, Any] = {}
    ent = resolve_booking_entities(
        text, timezone_name=fc.timezone_name, reference_now=fc.reference_now
    )
    name = ent.doctor_name or entities.get("doctor_name")
    if name:
        args["doctor_name"] = name
    dept = ent.department_or_specialisation or entities.get("department_or_specialisation")
    if dept and not name:  # a named doctor wins: "about my thyroid" is the topic, not a filter
        args["specialisation_or_department"] = dept
    if not args and flow["step"] == "doctor" and flow.get("asked") and len(text.split()) <= 4:
        args["doctor_name"] = text
    if not args:
        data_flow = new_flow("consult", "doctor", data)
        data_flow["asked"] = True
        return FlowResult(
            "Which doctor would you like to talk to? You can say a name or a specialty.", data_flow
        )
    entry = fc.call("lookup_doctor_profile", args)
    docs = (entry.get("result") or {}).get("doctors") or []
    if not docs:
        data_flow = new_flow("consult", "doctor", data)
        data_flow["asked"] = True
        return FlowResult(
            "I could not find a doctor matching that. Which doctor or specialty would you like?",
            data_flow,
        )
    if len(docs) > 1:
        data["candidates"] = [doctor_dict(d) for d in docs[:3]]
        names = ", ".join(f"{d['full_name']} ({d['specialisation']})" for d in docs[:3])
        return FlowResult(
            f"I found {names}. Which one would you like to talk to?",
            new_flow("consult", "choose_doctor", data),
        )
    data["doctor"] = doctor_dict(docs[0])
    return None


def _pick_by_name(cands: list[dict[str, Any]], text: str) -> dict[str, Any] | None:
    low = text.lower()
    ordinals = {
        "first": 0,
        "1st": 0,
        "one": 0,
        "second": 1,
        "2nd": 1,
        "two": 1,
        "third": 2,
        "3rd": 2,
    }
    for w, i in ordinals.items():
        if re.search(rf"\b{w}\b", low) and i < len(cands):
            return cands[i]
    hits = [
        c
        for c in cands
        if any(
            re.search(rf"\b{t}\b", low)
            for t in re.findall(r"[a-z]{3,}", c["full_name"].lower())
            if t != "doctor"
        )
    ]
    return hits[0] if len(hits) == 1 else None


# ---- care team messages --------------------------------------------------------------------


def _message_prompt(data: dict[str, Any]) -> tuple[str, str]:
    if not data.get("queue"):
        return "queue", (
            "Who should I send it to: the nurses, pharmacy, lab, billing, the front desk, or a doctor?"
        )
    if data["queue"] == "doctor" and not data.get("doctor"):
        return "doctor", "Which doctor is it for?"
    if not data.get("body"):
        return "body", "What would you like to say? I will read it back before sending."
    target = (
        data["doctor"]["full_name"]
        if data["queue"] == "doctor"
        else "the " + QUEUE_LABEL[data["queue"]]
    )
    return "confirm", f'I will send this to {target}: "{data["body"]}". Shall I send it?'


def _message_create(fc: FlowContext, data: dict[str, Any]) -> FlowResult:
    queue = data["queue"]
    kind = data.get("kind") or "question"
    args: dict[str, Any] = {
        "queue": queue,
        "kind": kind,
        "subject": _clip(data.get("subject") or data["body"], 80),
        "message": data["body"],
    }
    if queue == "doctor":
        args["assigned_doctor_id"] = data["doctor"]["doctor_id"]
    if data.get("related_id"):
        args["related_id"] = data["related_id"]
    entry = fc.call("create_care_task", args, approved=True)
    if not entry["success"]:
        return FlowResult(f"I could not send that message: {_err(entry)}.")
    res = entry["result"]
    target = res.get("doctor_name") or "the " + QUEUE_LABEL.get(
        res.get("queue", queue), "care team"
    )
    return FlowResult(
        f"Sent to {target}. They will reply here, and I will let you know as soon as they do."
    )


def message(
    fc: FlowContext,
    flow: dict[str, Any] | None,
    entities: dict[str, Any],
    *,
    seed: dict[str, Any] | None = None,
) -> FlowResult:
    text = fc.text
    if flow is None or flow["type"] != "message":
        flow = new_flow("message", "queue", seed or {})
        flow_is_new = True
    else:
        flow_is_new = False
    data: dict[str, Any] = flow["data"]
    step = flow["step"]

    if step == "confirm":
        verdict = fc.yes_no()
        if verdict == "confirm":
            return _message_create(fc, data)
        if verdict == "reject" or wants_cancel(text):
            return FlowResult("Okay, I have not sent anything.")
        return FlowResult(
            "I have not sent anything yet. Please say yes to send it, or no to cancel.", flow
        )

    before = {k: v for k, v in data.items() if k != "_stalls"}
    if not data.get("queue"):
        q = _queue_from(text)
        if q:
            data["queue"] = q
    if data.get("queue") == "doctor" and not data.get("doctor"):
        _resolve_message_doctor(fc, data, text, entities)
    if not data.get("body"):
        body = parse_message_body(text)
        if body is None and step == "body" and not flow_is_new:
            body = _clip(text.strip(" ."), 600) if len(text.split()) >= 2 else None
        if body:
            data["body"] = _clip(body, 600)
            if re.search(r"call me back|callback|call back", text, re.I):
                data["kind"] = "callback"
    nstep, prompt = _message_prompt(data)
    stalled = (
        not flow_is_new
        and nstep == step
        and before == {k: v for k, v in data.items() if k != "_stalls"}
    )
    data["_stalls"] = int(data.get("_stalls", 0)) + 1 if stalled else 0
    if stalled and nstep == "doctor":
        prompt = (
            "Tell me the doctor's name, say my doctor, or tell me what is bothering you and "
            "I will suggest the right specialist."
        )
    elif stalled and nstep == "queue":
        prompt = (
            "I can send it to a doctor, the nurses, pharmacy, lab, billing or the front desk. "
            "Or, if you want an appointment, just say book an appointment."
        )
    return FlowResult(prompt, new_flow("message", nstep, data))


def _resolve_message_doctor(
    fc: FlowContext, data: dict[str, Any], text: str, entities: dict[str, Any]
) -> None:
    ent = resolve_booking_entities(
        text, timezone_name=fc.timezone_name, reference_now=fc.reference_now
    )
    name = ent.doctor_name or entities.get("doctor_name")
    if name:
        entry = fc.call("lookup_doctor_profile", {"doctor_name": name})
        docs = (entry.get("result") or {}).get("doctors") or []
        if len(docs) == 1:
            data["doctor"] = doctor_dict(docs[0])
        return
    if re.search(r"\bmy doctor\b|\bthe doctor\b", text, re.I) or data.get("my_doctor"):
        entry = fc.call("get_patient_appointments", {})
        appts = (entry.get("result") or {}).get("appointments") or []
        appts = [a for a in appts if a.get("status") != "cancelled"]
        appts = sorted(appts, key=lambda a: a["scheduled_at"], reverse=True)
        if appts:
            det = fc.call("get_doctor_details", {"doctor_id": appts[0]["doctor_id"]})
            doc = (det.get("result") or {}).get("doctor")
            if det["success"] and doc:
                data["doctor"] = {"doctor_id": doc["doctor_id"], "full_name": doc["full_name"]}


# ---- reading and replying to care messages -------------------------------------------------


def _who(m: dict[str, Any]) -> str:
    return m.get("author_name") or m["author_role"].replace("_", " ")


def read_messages(fc: FlowContext) -> FlowResult:
    entry = fc.call("get_unread_care_messages")
    msgs = (entry.get("result") or {}).get("messages") or []
    if not msgs:
        return FlowResult(
            "You have no new messages from your care team. "
            "Would you like me to send a question to a nurse, the pharmacy, the lab, billing or a doctor?"
        )
    shown = msgs[:3]
    lines = [f'From {_who(m)}, regarding "{m["subject"]}": {_clip(m["body"], 500)}' for m in shown]
    shown_tasks = {m["task_id"] for m in shown}
    fully_read = [t for t in shown_tasks if all(m in shown for m in msgs if m["task_id"] == t)]
    if fully_read:
        fc.call("mark_care_messages_read", {"task_ids": fully_read})
    more = len(msgs) - len(shown)
    tail = f" You have {more} more unread." if more else ""
    reply = (
        f"You have {len(msgs)} new message{'s' if len(msgs) != 1 else ''}. "
        + " ".join(lines)
        + tail
        + " Would you like to reply?"
    )
    return FlowResult(reply, new_flow("reply_offer", "offer", {"task_id": shown[-1]["task_id"]}))


def reply_message(
    fc: FlowContext, flow: dict[str, Any] | None, entities: dict[str, Any]
) -> FlowResult:
    text = fc.text
    data: dict[str, Any] = {}
    step = "body"
    if flow and flow["type"] == "reply":
        data, step = flow["data"], flow["step"]
    elif flow and flow["type"] == "reply_offer":
        data = {"task_id": flow["data"].get("task_id")}

    if step == "confirm":
        verdict = fc.yes_no()
        if verdict == "confirm":
            entry = fc.call(
                "reply_care_task", {"task_id": data["task_id"], "body": data["body"]}, approved=True
            )
            if not entry["success"]:
                return FlowResult(f"I could not send your reply: {_err(entry)}.")
            return FlowResult("Your reply is sent. I will tell you as soon as they answer.")
        if verdict == "reject" or wants_cancel(text):
            return FlowResult("Okay, I have not sent your reply.")
        return FlowResult("I have not sent it yet. Please say yes to send, or no to cancel.", flow)

    if not data.get("task_id"):
        entry = fc.call("list_my_care_tasks")
        tasks = [
            t
            for t in (entry.get("result") or {}).get("tasks") or []
            if t["status"] not in {"resolved", "declined", "cancelled"}
            and t.get("last_staff_message")
        ]
        if not tasks:
            return FlowResult(
                "There is no open conversation from your care team to reply to. "
                "I can send a new message instead. Who is it for?"
            )
        data["task_id"] = tasks[0]["task_id"]
        data["task_label"] = tasks[0].get("last_staff_author") or "your care team"
    body = parse_message_body(text)
    if (
        body is None
        and flow
        and flow["type"] == "reply"
        and step == "body"
        and len(text.split()) >= 2
    ):
        body = _clip(text.strip(" ."), 600)
    if flow and flow["type"] == "reply_offer" and body is None:
        low = text.lower()
        # "Yes, reply" / "yes" to the offer: ask for the content.
        if fc.yes_no() == "confirm" or re.search(r"\breply\b", low):
            return FlowResult(
                "Go ahead, what would you like to say?", new_flow("reply", "body", data)
            )
    if not body:
        return FlowResult(
            "What would you like to say in your reply?", new_flow("reply", "body", data)
        )
    data["body"] = _clip(body, 600)
    return FlowResult(
        f'I will reply: "{data["body"]}". Shall I send it?', new_flow("reply", "confirm", data)
    )


# ---- results, prescriptions, bills ---------------------------------------------------------

_FLAG_WORDS = {"h": "high", "l": "low", "hh": "critically high", "ll": "critically low"}


def _result_line(r: dict[str, Any]) -> str:
    val = f"{r['analyte']} {r['value']}" + (f" {r['unit']}" if r.get("unit") else "")
    if r.get("reference_range"):
        val += f", reference range {r['reference_range']}"
    if r.get("flag"):
        val += f", flagged {_FLAG_WORDS.get(str(r['flag']).lower(), r['flag'])}"
    return val


_DOCUMENT_RE = re.compile(
    r"\b(download\w*|pdfs?|docx?|documents?|copy|print\w*|save|files?)\b", re.I
)


def wants_document(text: str) -> bool:
    return bool(_DOCUMENT_RE.search(text))


def lab_results(fc: FlowContext) -> FlowResult:
    text = fc.text
    entry = fc.call("get_released_lab_results")
    if not entry["success"]:
        return FlowResult("I couldn't check your released results. Please try again.")
    orders = (entry.get("result") or {}).get("orders") or []
    if not orders:
        return FlowResult(
            "You have no released test results yet. Results show up here once the lab and your "
            "doctor release them, and I will tell you when they do. Would you like me to ask the lab about a report?",
            new_flow(
                "frontdesk_offer",
                "offer",
                {"queue": "lab", "body": "Could you let me know the status of my test report?"},
            ),
        )
    o = orders[0]
    results = o["results"]
    flagged = [
        r for r in results if r.get("flag") and str(r["flag"]).lower() not in {"n", "normal"}
    ]
    if flagged:
        spoken = (
            f"{len(flagged)} of {len(results)} values are outside the reference range: "
            + "; ".join(_result_line(r) for r in flagged[:4])
            + (f", and {len(flagged) - 4} more" if len(flagged) > 4 else "")
            + "."
        )
    else:
        spoken = f"{len(results)} values reported with no abnormal flags recorded."
    when = f", released {_fmt_date(o['released_at'])}" if o.get("released_at") else ""
    by = f", ordered by {o['ordering_doctor_name']}" if o.get("ordering_doctor_name") else ""
    other = (
        f" You have {len(orders) - 1} other released result set{'s' if len(orders) > 2 else ''} as well."
        if len(orders) > 1
        else ""
    )
    ask = (
        f"Would you like me to ask {o['ordering_doctor_name']} what these mean?"
        if o.get("ordering_doctor_name")
        else "Would you like me to ask a doctor about these?"
    )
    screen = (
        " Your report is ready below; tap Download PDF to save it."
        if wants_document(text)
        else " The full report is on your screen, with a Download PDF option."
    )
    reply = f"Your {o['test_name']} results{when}{by}: {spoken}{screen}{other} {ask}"
    return FlowResult(
        reply,
        new_flow(
            "results_offer",
            "offer",
            {"doctor_name": o.get("ordering_doctor_name"), "test_name": o["test_name"]},
        ),
    )


_RX_STATUS = {
    "issued": "issued",
    "sent_to_pharmacy": "with the pharmacy",
    "ready": "ready for pickup",
    "dispensed": "dispensed",
    "cancelled": "cancelled",
}


def _rx_item(i: dict[str, Any]) -> str:
    parts = [i["drug"], i.get("strength"), i.get("form")]
    text = " ".join(p for p in parts if p)
    extra = ", ".join(
        p
        for p in (
            i.get("dose"),
            i.get("frequency"),
            f"for {i['duration']}" if i.get("duration") else None,
        )
        if p
    )
    return f"{text} ({extra})" if extra else text


def prescriptions(fc: FlowContext) -> FlowResult:
    entry = fc.call("get_my_prescriptions")
    if not entry["success"]:
        return FlowResult("I couldn't check your prescriptions. Please try again.")
    rows = (entry.get("result") or {}).get("prescriptions") or []
    if not rows:
        return FlowResult(
            "I do not see any prescriptions on your record yet. Is there anything else I can help with?"
        )
    lines = []
    for r in rows[:2]:
        who = f" from {r['doctor_name']}" if r.get("doctor_name") else ""
        meds = "; ".join(_rx_item(i) for i in r["items"])
        line = f"Prescription{who}, {_fmt_date(r['issued_at'])}: {meds}. Status: {_RX_STATUS.get(r['status'], r['status'])}."
        if r.get("quote_total") is not None:
            line += f" Pharmacy quote: {r['quote_total']} rupees."
        if r.get("pharmacy_note"):
            line += f" Pharmacy note: {_clip(r['pharmacy_note'], 200)}"
        lines.append(line)
    more = f" You have {len(rows) - 2} older prescription(s) too." if len(rows) > 2 else ""
    doc = " Tap Download PDF below to save a copy." if wants_document(fc.text) else ""
    reply = " ".join(lines) + more + doc + " Would you like me to request a refill?"
    return FlowResult(reply, new_flow("refill_offer", "offer", {}))


def refill(fc: FlowContext, flow: dict[str, Any] | None) -> FlowResult:
    text = fc.text
    data: dict[str, Any] = flow["data"] if flow and flow["type"] == "refill" else {}
    step = flow["step"] if flow and flow["type"] == "refill" else "pick"

    if step == "confirm":
        verdict = fc.yes_no()
        if verdict == "confirm":
            entry = fc.call(
                "request_prescription_refill",
                {"prescription_id": data["prescription_id"]},
                approved=True,
            )
            if not entry["success"]:
                return FlowResult(f"I could not send the refill request: {_err(entry)}.")
            return FlowResult(
                f"Refill request sent to the pharmacy for {data['label']}. "
                "They will update you here, and I will tell you when they reply."
            )
        if verdict == "reject" or wants_cancel(text):
            return FlowResult("Okay, I have not requested a refill.")
        return FlowResult(
            "I have not sent it yet. Please say yes to request the refill, or no to cancel.", flow
        )

    entry = fc.call("get_my_prescriptions")
    rows = [
        r
        for r in (entry.get("result") or {}).get("prescriptions") or []
        if r["status"] != "cancelled"
    ]
    if not rows:
        return FlowResult(
            "I could not find an active prescription to refill. Would you like me to ask the pharmacy for you?",
            new_flow(
                "frontdesk_offer",
                "offer",
                {"queue": "pharmacy", "body": "I would like to ask about a medicine refill."},
            ),
        )
    pick = rows[0] if len(rows) == 1 else None
    if len(rows) > 1:
        low = text.lower()
        hits = [r for r in rows if any(i["drug"].lower() in low for i in r["items"])]
        if len(hits) == 1:
            pick = hits[0]
        else:
            cands = rows[:3]
            for w, idx in (("first", 0), ("second", 1), ("third", 2), ("latest", 0), ("recent", 0)):
                if re.search(rf"\b{w}\b", low) and idx < len(cands):
                    pick = cands[idx]
    if pick is None:
        opts = "; ".join(
            f"{', '.join(i['drug'] for i in r['items'])} from {_fmt_date(r['issued_at'])}"
            for r in rows[:3]
        )
        return FlowResult(f"Which prescription: {opts}?", new_flow("refill", "pick", {}))
    label = ", ".join(i["drug"] for i in pick["items"])
    who = f" from {pick['doctor_name']}" if pick.get("doctor_name") else ""
    return FlowResult(
        f"I will ask the pharmacy to refill your prescription{who}: {label}. Shall I send the request?",
        new_flow("refill", "confirm", {"prescription_id": pick["prescription_id"], "label": label}),
    )


def _how_to_pay(fc: FlowContext) -> str:
    entry = fc.call("get_hospital_knowledge", {"topic": "billing_insurance_payments"})
    text = (entry.get("result") or {}).get("text") or ""
    lines = [ln.strip() for ln in re.sub(r"[#*_`]", " ", text).splitlines() if len(ln.strip()) > 50]
    sentences = [x for ln in lines for x in re.split(r"(?<=[.!?])\s+", ln)]
    picks = [
        s.strip() for s in sentences if re.search(r"Cashier Counter|Accepted at all counters", s)
    ][:2]
    desk = destination(fc.ctx.db, "A-012")
    policy = " ".join(picks) or "You can pay at the billing counter."
    return policy + (f" For in-person payment, go to {desk}." if desk else "")


def bills(fc: FlowContext) -> FlowResult:
    entry = fc.call("get_my_invoices")
    if not entry["success"]:
        return FlowResult("I couldn't check your bills. Please try again.")
    rows = (entry.get("result") or {}).get("invoices") or []
    if not rows:
        return FlowResult(
            "You have no bills on record right now. Is there anything else I can help with?"
        )
    due = [r for r in rows if r["status"] in {"unpaid", "partially_paid"}]
    show = (due or rows)[:2]
    lines = []
    for r in show:
        line = f"Bill of {r['total']} rupees from {_fmt_date(r['created_at'])}: insurance covered {r['insurance_covered']}, you owe {r['patient_due']} rupees, status {r['status'].replace('_', ' ')}"
        if r.get("due_date"):
            line += f", due {_fmt_date(r['due_date'])}"
        lines.append(line + ".")
    head = (
        f"You have {len(due)} bill{'s' if len(due) != 1 else ''} to pay. "
        if due
        else "Nothing is due right now. "
    )
    reply = (
        head
        + " ".join(lines)
        + " "
        + _how_to_pay(fc)
        + (" Tap Download PDF below to save a copy." if wants_document(fc.text) else "")
        + " Want me to send a question to billing about any of this?"
    )
    return FlowResult(
        reply, new_flow("billing_offer", "offer", {"invoice_id": show[0]["invoice_id"]})
    )


def billing_query(
    fc: FlowContext, flow: dict[str, Any] | None, entities: dict[str, Any]
) -> FlowResult:
    data: dict[str, Any] = {}
    if flow and flow["type"] == "billing_offer":
        data = {
            "queue": "billing",
            "kind": "billing_query",
            "related_id": flow["data"].get("invoice_id"),
        }
    else:
        inv = fc.call("get_my_invoices")
        rows = (inv.get("result") or {}).get("invoices") or []
        data = {"queue": "billing", "kind": "billing_query"}
        if rows:
            due = [r for r in rows if r["status"] in {"unpaid", "partially_paid"}]
            data["related_id"] = (due or rows)[0]["invoice_id"]
    words = fc.text.split()
    if len(words) >= 6:  # a described problem is itself the message
        data["body"] = _clip(fc.text.strip(" ."), 600)
    elif parse_message_body(fc.text):
        data["body"] = parse_message_body(fc.text)
    return message(fc, None, entities, seed=data)


# ---- registration --------------------------------------------------------------------------

_CONSENT_RE = re.compile(
    r"\b(i|we)\s+(do\s+|hereby\s+|fully\s+|totally\s+)?(consent|agree|accept)\b|\bi give (my )?consent\b|\bconsent given\b",
    re.IGNORECASE,
)
_NO_CONSENT_RE = re.compile(
    r"\b(do not|don'?t|won'?t|will not|no|not)\s+(consent|agree)\b|\bno consent\b", re.IGNORECASE
)


def has_consent_statement(text: str, speech_confidence: float | None = None) -> bool:
    if speech_confidence is not None and speech_confidence < 0.6:
        return False  # an unclear transcript is never consent
    return bool(_CONSENT_RE.search(text)) and not _NO_CONSENT_RE.search(text)


def _reg_summary(data: dict[str, Any], patient_name: str) -> str:
    return (
        f"registration for {patient_name}; emergency contact {data['ec_name']}, "
        f"{data['ec_phone']}; insurance: {data['insurance']}"
    )


def _reg_next(data: dict[str, Any], patient_name: str) -> tuple[str, str]:
    if not data.get("ec_name"):
        return "ec_name", "Who should we call in an emergency? Please tell me their name."
    if not data.get("ec_phone"):
        return "ec_phone", f"Thanks. What is {data['ec_name']}'s phone number?"
    if not data.get("insurance"):
        return "insurance", "Do you have health insurance, or will you pay yourself?"
    return "confirm", (
        f"Here is what I will submit: {_reg_summary(data, patient_name)}. "
        "Is that right? To submit it, please say yes and also say 'I consent' to the hospital "
        "keeping these details for your registration."
    )


def _reg_ingest(data: dict[str, Any], step: str, text: str) -> None:
    phone = parse_phone(text)
    if step == "ec_name" or (not data.get("ec_name") and step not in {"ec_phone", "insurance"}):
        name = parse_person_name(text)
        if name:
            data["ec_name"] = name
            rel = _REL_RE.search(text)
            if rel:
                data["ec_relationship"] = rel.group(1).lower()
    if (
        phone
        and not data.get("ec_phone")
        and (step in {"ec_name", "ec_phone"} or data.get("ec_name"))
    ):
        data["ec_phone"] = phone
    if step in {"insurance", "insurance_name"} and not data.get("insurance"):
        low = text.lower()
        if re.search(
            r"self|no insurance|none|don'?t have|do not have|myself|cash|out of pocket|^no\b", low
        ):
            data["insurance"] = "Self-pay"
        elif step == "insurance_name" or not re.match(r"^(yes|yeah|yep|i do|sure)\b", low):
            cleaned = re.sub(
                r"^(it'?s|its|my insurance is|with|from|through|i have)\s+",
                "",
                text.strip(" ."),
                flags=re.I,
            )
            if len(cleaned) >= 2:
                data["insurance"] = (
                    _title(_clip(cleaned, 60)) if cleaned.islower() else _clip(cleaned, 60)
                )
        pol = re.search(r"policy (?:number |no\.? )?(?:is )?([A-Za-z0-9-]{4,})", text, re.I)
        if pol:
            data["policy"] = pol.group(1)


def _name_parts(claim: str, profile) -> tuple[str, str]:
    toks = claim.split()
    if len(toks) == 1:
        return toks[0], profile.last_name
    return toks[0], " ".join(toks[1:])


def register(fc: FlowContext, flow: dict[str, Any] | None, entities: dict[str, Any]) -> FlowResult:
    text = fc.text
    patient = fc.patient
    full = f"{patient.first_name} {patient.last_name}"
    fresh = flow is None or flow["type"] != "register"
    if fresh:
        flow = new_flow("register", "start", {})
    assert flow is not None
    data: dict[str, Any] = flow["data"]
    step = flow["step"]

    if step == "start":
        status = fc.call("get_registration_status")
        res = status.get("result") or {}
        vs = res.get("verification_status")
        if vs == "verified":
            return FlowResult(
                "Your hospital registration is already verified. Is there anything else I can help with?"
            )
        if vs == "pending":
            return FlowResult(
                "You have already submitted your registration, and it is waiting for staff verification. "
                "I will let you know once it is verified."
            )
        claim = entities.get("person_name") or parse_name_claim(text)
        claim = _title(claim) if claim else None
        id_m = re.search(r"\b(?:id|passport|aadhaar)\s*[:#]?\s*([A-Za-z0-9\-]{4,})", text, re.I)
        if id_m:
            data["id_reference"] = id_m.group(1)
        if claim:
            claim_tokens = {t.lower() for t in claim.replace(".", "").split()}
            profile_tokens = set(full.lower().split())
            if not claim_tokens <= profile_tokens:
                data["claimed_name"] = claim
                return FlowResult(
                    f"You are signed in as {full}. Is {claim} a correction to your name, or are you "
                    "registering someone else?",
                    new_flow("register", "name_conflict", data),
                )
        nstep, prompt = _reg_next(data, full)
        return FlowResult(
            f"Sure, I can register you as {full}. {prompt}", new_flow("register", nstep, data)
        )

    if step == "name_conflict":
        low = text.lower()
        claim = data["claimed_name"]
        if re.search(
            r"someone else|another person|my (wife|husband|mother|father|son|daughter|brother|sister|friend|child|kid|mom|dad)|not me|for (him|her|them)|different person",
            low,
        ):
            return FlowResult(
                "I can only register the person signed in to this account, and registering someone "
                "else is not supported yet. They can sign up with their own account, or the front "
                f"desk can help them in person. Would you like to carry on with your own registration as {full}?",
                new_flow("register", "own_or_exit", data),
            )
        if re.search(
            r"correct|change|update|fix|spell|wrong|mistake|my name|me\b|yes|yeah|that'?s me|it is me",
            low,
        ):
            first, last = _name_parts(claim, patient)
            data["new_first"], data["new_last"] = first, last
            return FlowResult(
                f"I can update your name on file from {full} to {first} {last}. Shall I do that?",
                new_flow("register", "name_fix", data),
            )
        return FlowResult(
            f"Sorry, I did not catch that. Is {claim} a correction to your name as {full}, or are you registering someone else?",
            flow,
        )

    if step == "own_or_exit":
        if fc.yes_no() == "confirm" or re.search(r"\b(own|myself|me)\b", text.lower()):
            step = "ec_name"
            flow = new_flow("register", step, data)
        else:
            return FlowResult(
                "No problem. I have not registered anyone. Is there anything else I can help with?"
            )

    if step == "name_fix":
        verdict = fc.yes_no()
        if verdict == "confirm":
            entry = fc.call(
                "update_patient_profile",
                {"first_name": data["new_first"], "last_name": data["new_last"]},
                approved=True,
            )
            if not entry["success"]:
                return FlowResult(f"I could not update your name: {_err(entry)}.")
            new_full = f"{data['new_first']} {data['new_last']}"
            full = new_full
            data.pop("claimed_name", None)
            nstep, prompt = _reg_next(data, full)
            return FlowResult(
                f"Done, your name on file is now {new_full}. Let us continue your registration. {prompt}",
                new_flow("register", nstep, data),
            )
        if verdict == "reject":
            return FlowResult(
                "Okay, I have left your name as it is and have not registered anything."
            )
        return FlowResult("Please say yes to update your name, or no to leave it.", flow)

    if step in {"confirm", "consent"}:
        low = text.lower()
        consent = has_consent_statement(text, fc.speech_confidence)
        if _NO_CONSENT_RE.search(text) or fc.yes_no() == "reject":
            return FlowResult("Understood. I have not submitted your registration.")
        verdict = fc.yes_no(
            re.sub(r"\bi\s+(?:do\s+)?(?:consent|agree|accept)\b.*$", "", low).strip(" ,.")
        )
        if verdict == "confirm":
            data["yes_seen"] = True
        if consent:
            data["consent_seen"] = True
            data["consent_statement"] = _clip(text, 200)
        if data.get("yes_seen") and data.get("consent_seen"):
            info = {
                "submitted_via": "ai_agent",
                "emergency_contact_name": data["ec_name"],
                "emergency_contact_phone": data["ec_phone"],
                "insurance_provider": data["insurance"],
                "synthetic_policy_number": data.get("policy", ""),
                "notes": "",
                "consent_accepted": True,
                "consent_statement": data["consent_statement"],
            }
            if data.get("ec_relationship"):
                info["emergency_contact_relationship"] = data["ec_relationship"]
            if data.get("id_reference"):
                info["id_reference"] = data["id_reference"]
            entry = fc.call(
                "submit_registration",
                {
                    "journey_id": str(fc.ctx.journey_id) if fc.ctx.journey_id else None,
                    "submitted_info": info,
                },
                approved=True,
            )
            if not entry["success"]:
                return FlowResult(f"I could not submit your registration: {_err(entry)}.")
            ref = str(entry["result"].get("registration_id", ""))[:8]
            desk = destination(fc.ctx.db, "A-002")
            return FlowResult(
                f"Your registration is submitted, reference {ref}. It now waits for staff verification, "
                "and I will let you know as soon as it is verified."
                + (f" If you need help when you arrive, go to {desk}." if desk else "")
            )
        if data.get("yes_seen") and not data.get("consent_seen"):
            return FlowResult(
                "Thank you. I also need your consent in your own words. Please say 'I consent' if you "
                "agree to the hospital keeping these details for your registration.",
                new_flow("register", "consent", data),
            )
        if data.get("consent_seen") and not data.get("yes_seen"):
            return FlowResult(
                f"Thank you. Are the details right: {_reg_summary(data, full)}? Please say yes to submit, or tell me what to change.",
                new_flow("register", "confirm", data),
            )
        # Possibly a correction.
        if re.search(r"\bname\b|\bphone\b|\bnumber\b|insurance", low):
            for k in ("ec_name", "ec_phone", "insurance"):
                if (
                    (k == "ec_name" and "name" in low)
                    or (k == "ec_phone" and re.search(r"phone|number", low))
                    or (k == "insurance" and "insurance" in low)
                ):
                    data.pop(k, None)
            data.pop("yes_seen", None)
            data.pop("consent_seen", None)
            nstep, prompt = _reg_next(data, full)
            return FlowResult(prompt, new_flow("register", nstep, data))
        return FlowResult(
            "I have not submitted anything yet. Please say yes and 'I consent' to submit, or tell me what to change.",
            flow,
        )

    # slot filling: ec_name, ec_phone, insurance, insurance_name
    _reg_ingest(data, step, text)
    if (
        step == "insurance"
        and not data.get("insurance")
        and re.match(r"^(yes|yeah|yep|i do|sure)\b", text.lower())
    ):
        return FlowResult(
            "Which insurance provider is it?", new_flow("register", "insurance_name", data)
        )
    nstep, prompt = _reg_next(data, full)
    if nstep == step:
        prompt = {
            "ec_name": "Sorry, I did not get a name. Who should we call in an emergency?",
            "ec_phone": "Sorry, I need a ten digit phone number. What is it?",
            "insurance": "Sorry, do you have health insurance, or will you pay yourself?",
        }.get(nstep, prompt)
    return FlowResult(prompt, new_flow("register", nstep, data))


# ---- offers (one-turn follow-ups) ----------------------------------------------------------


def offer_followup(
    fc: FlowContext, flow: dict[str, Any], entities: dict[str, Any]
) -> FlowResult | None:
    """Handle the reply to a one-turn offer. None means the offer does not apply."""
    kind = flow["type"]
    verdict = fc.yes_no()
    if kind == "frontdesk_offer":
        if verdict == "confirm":
            data = dict(flow["data"])
            queue = data.get("queue") or "front_desk"
            seed = {"queue": queue, "body": data["body"]}
            return message_prefilled(fc, seed)
        return None
    if kind == "results_offer":
        if verdict == "confirm":
            d = flow["data"]
            body = f"Could you please explain my {d['test_name']} results to me?"
            seed: dict[str, Any] = {"body": body, "queue": "front_desk"}
            if d.get("doctor_name"):
                entry = fc.call("lookup_doctor_profile", {"doctor_name": d["doctor_name"]})
                docs = (entry.get("result") or {}).get("doctors") or []
                if len(docs) == 1:
                    seed = {"queue": "doctor", "doctor": doctor_dict(docs[0]), "body": body}
            return message_prefilled(fc, seed)
        return None
    return None


def message_prefilled(fc: FlowContext, seed: dict[str, Any]) -> FlowResult:
    nstep, prompt = _message_prompt(seed)
    return FlowResult(prompt, new_flow("message", nstep, seed))


# ---- dispatcher ----------------------------------------------------------------------------

MEDICAL_REFUSAL_EN = (
    "I cannot diagnose conditions, read results for you or suggest medicines, because that "
    "needs a doctor."
)


def reask(fc: FlowContext, flow: dict[str, Any]) -> str:
    """The question the patient was last asked, for gentle re-prompting after a pause."""
    t, step, data = flow["type"], flow["step"], flow["data"]
    try:
        if t == "register":
            if step in {"name_conflict", "own_or_exit", "name_fix"}:
                return "Shall we continue with the registration?"
            return _reg_next(data, f"{fc.patient.first_name} {fc.patient.last_name}")[1]
        if t == "consult" and data.get("doctor"):
            return _consult_prompt(data)[1]
        if t == "consult":
            return "Which doctor would you like to talk to?"
        if t == "message":
            return _message_prompt(data)[1]
        if t == "reply":
            if step == "confirm":
                return f'I will reply: "{data["body"]}". Shall I send it?'
            return "What would you like to say in your reply?"
        if t == "refill":
            return (
                "Shall I send the refill request?" if step == "confirm" else "Which prescription?"
            )
    except (KeyError, IndexError):
        pass
    offer = {
        "read_offer": "Shall I read your new message?",
        "reply_offer": "Would you like to reply?",
        "triage_offer": "Shall I check the doctor's open times, or would you like a consult?",
        "results_offer": "Would you like me to ask the doctor about those results?",
        "refill_offer": "Would you like me to request a refill?",
        "frontdesk_offer": "Shall I message the front desk about that?",
        "billing_offer": "Would you like me to send a question to billing?",
    }.get(t)
    return offer or "Would you like me to go ahead with that?"


_RECORD_WORDS = {
    "lab": r"\b(reports?|results?|tests?|lab|blood work)\b",
    "prescription": r"\b(prescriptions?|medicines?|medications?|tablets?|drugs?)\b",
    "invoice": r"\b(bills?|invoices?|payments?|dues?|owe)\b",
    "appointment": r"\b(?:appointments?|booking slips?|visit slips?)\b",
}
_ALL_DOCS_RE = re.compile(
    r"\b(?:all|every)(?: my| of my| available| downloadable| medical)* "
    r"(?:documents?|records?|papers?|files?|pdfs?)\b",
    re.I,
)


def requests_all_documents(text: str) -> bool:
    return bool(_ALL_DOCS_RE.search(text))


def record_kinds(text: str) -> list[str]:
    """Which records a request names: 'report and prescription', 'all my documents'."""
    if requests_all_documents(text):
        return list(_RECORD_WORDS)
    positions = {
        key: hit.start()
        for key, pattern in _RECORD_WORDS.items()
        if (hit := re.search(pattern, text, re.I))
    }
    return sorted(positions, key=positions.get)


def records_bundle(fc: FlowContext, kinds: list[str]) -> FlowResult:
    """Several records in one go: one short spoken line each, every card shown below."""
    from app.agent.questions import Answers, Plan, Question

    plan = Plan([Question(kind, fc.text) for kind in kinds])
    return FlowResult(Answers(fc, None, limit=len(kinds)).run(plan))


def dispatch(
    intent: AgentIntent, fc: FlowContext, flow: dict[str, Any] | None, entities: dict[str, Any]
) -> FlowResult:
    """Run one turn of a care intent. Returns reply text, the next flow state and safety flag."""
    text = fc.text
    if entities.get("_declined"):
        return FlowResult("No problem. Is there anything else I can help you with?")
    if flow and flow["type"] in MULTI_STEP_FLOWS and hard_cancel(text):
        return FlowResult("Okay, I have stopped that. Nothing was sent or submitted.")
    if entities.get("_filler") or intent == AgentIntent.SMALL_TALK:
        if flow and entities.get("_filler"):
            return FlowResult(small_talk_reply(text, reask(fc, flow)), flow)
        return FlowResult(small_talk_reply(text), flow)

    if intent == AgentIntent.CAPABILITIES:
        return FlowResult(CAPABILITIES_TEXT)
    if intent == AgentIntent.SYMPTOM_TRIAGE:
        return triage(fc, entities.get("symptom_text") or text)
    if intent == AgentIntent.MEDICAL_CONCERN:
        from app.agent.triage import has_symptom_cue

        if has_symptom_cue(text):
            res = triage(fc, entities.get("symptom_text") or text)
            res.reply = f"{MEDICAL_REFUSAL_EN} {res.reply}"
        else:
            res = FlowResult(
                f"{MEDICAL_REFUSAL_EN} I can find you the right doctor, or send your question to "
                "your care team. Which would you like?"
            )
        res.safety_flagged = True
        return res
    if intent in {AgentIntent.REGISTER_PATIENT, AgentIntent.SUBMIT_REGISTRATION}:
        return register(fc, flow, entities)
    if intent == AgentIntent.REQUEST_CONSULTATION:
        return consult(fc, flow, entities)
    if intent == AgentIntent.MESSAGE_CARE_TEAM:
        if flow and flow["type"] in {"frontdesk_offer", "results_offer"}:
            followed = offer_followup(fc, flow, entities)
            if followed is not None:
                return followed
        return message(fc, flow, entities)
    if intent == AgentIntent.READ_CARE_MESSAGES:
        return read_messages(fc)
    if intent == AgentIntent.REPLY_CARE_MESSAGE:
        return reply_message(fc, flow, entities)
    if intent in RECORD_INTENTS and len(record_kinds(text)) >= 2:
        return records_bundle(fc, record_kinds(text))
    if intent == AgentIntent.CHECK_LAB_RESULTS:
        return lab_results(fc)
    if intent == AgentIntent.CHECK_PRESCRIPTIONS:
        return prescriptions(fc)
    if intent == AgentIntent.REQUEST_REFILL:
        return refill(fc, flow)
    if intent == AgentIntent.CHECK_BILLS:
        return bills(fc)
    if intent == AgentIntent.BILLING_QUERY:
        return billing_query(fc, flow, entities)
    return FlowResult("")


RECORD_INTENTS = frozenset(
    {AgentIntent.CHECK_LAB_RESULTS, AgentIntent.CHECK_PRESCRIPTIONS, AgentIntent.CHECK_BILLS}
)

CARE_INTENTS = frozenset(
    {
        AgentIntent.REGISTER_PATIENT,
        AgentIntent.SUBMIT_REGISTRATION,
        AgentIntent.REQUEST_CONSULTATION,
        AgentIntent.SYMPTOM_TRIAGE,
        AgentIntent.CAPABILITIES,
        AgentIntent.SMALL_TALK,
        AgentIntent.MESSAGE_CARE_TEAM,
        AgentIntent.READ_CARE_MESSAGES,
        AgentIntent.REPLY_CARE_MESSAGE,
        AgentIntent.CHECK_LAB_RESULTS,
        AgentIntent.CHECK_PRESCRIPTIONS,
        AgentIntent.REQUEST_REFILL,
        AgentIntent.CHECK_BILLS,
        AgentIntent.BILLING_QUERY,
        AgentIntent.MEDICAL_CONCERN,
    }
)
