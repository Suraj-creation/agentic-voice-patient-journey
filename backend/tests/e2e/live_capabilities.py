"""Live end-to-end check of every patient-facing capability of the voice agent.

Runs real conversations against a running backend (and whatever LLM / translation provider it is
configured with), the same endpoint the voice relay posts each transcribed utterance to.
Not collected by pytest. Usage, from backend/ with the server on :8000:

    .venv/Scripts/python tests/e2e/live_capabilities.py [--only booking,hindi]

Needs backend/seed_credentials.local.txt (from app.scripts.seed_staff) to seed one patient's
records through the staff APIs. Creates a throwaway patient each run. Exit code 1 on any failure.
"""

from __future__ import annotations

import argparse
import pathlib
import re
import secrets
import sys
import time
from dataclasses import dataclass, field
from datetime import date, timedelta

import httpx

BASE = "http://localhost:8000/api/v1"
CREDS = pathlib.Path(__file__).resolve().parents[2] / "seed_credentials.local.txt"
DEFLECTIONS = ("sufficient verified", "contact reception", "insufficient", "i do not have")
DEVANAGARI = re.compile(r"[ऀ-ॿ]")


@dataclass
class Turn:
    say: str
    expect_any: tuple[str, ...] = ()  # at least one substring (case-insensitive) in the reply
    expect_tools: tuple[str, ...] = ()  # every tool name must have run this turn
    forbid: tuple[str, ...] = ()
    hindi_reply: bool | None = None  # True: reply must contain Devanagari; False: must not


@dataclass
class Scenario:
    key: str
    title: str
    turns: list[Turn]


@dataclass
class Result:
    scenario: str
    say: str
    reply: str
    ok: bool
    why: list[str] = field(default_factory=list)
    ms: int = 0


def _staff(c: httpx.Client, role: str) -> dict[str, str]:
    for line in CREDS.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[2] == role:
            r = c.post(f"{BASE}/auth/staff/login", json={"email": parts[0], "password": parts[1]})
            r.raise_for_status()
            return {"Authorization": f"Bearer {r.json()['access_token']}"}
    raise SystemExit(f"No {role} account in {CREDS.name}; run app.scripts.seed_staff first.")


def _patient(c: httpx.Client) -> tuple[dict[str, str], str]:
    email = f"e2e.{secrets.token_hex(3)}@example.com"
    pw = secrets.token_urlsafe(14)
    c.post(
        f"{BASE}/auth/register", json={"email": email, "password": pw, "full_name": "Meera Iyer"}
    )
    tok = c.post(f"{BASE}/auth/login", json={"email": email, "password": pw}).json()
    h = {"Authorization": f"Bearer {tok['access_token']}"}
    pid = c.post(
        f"{BASE}/patients",
        headers=h,
        json={"first_name": "Meera", "last_name": "Iyer", "date_of_birth": "1988-02-11"},
    ).json()["id"]
    return h, pid


def _seed_records(c: httpx.Client, pid: str) -> None:
    lab, doc, bill = _staff(c, "lab_technician"), _staff(c, "doctor"), _staff(c, "billing")
    oid = c.post(
        f"{BASE}/lab/orders", headers=lab, json={"patient_id": pid, "test_name": "Thyroid Profile"}
    ).json()["id"]
    c.post(
        f"{BASE}/lab/orders/{oid}/results",
        headers=lab,
        json={
            "results": [
                {
                    "analyte": "TSH",
                    "value": "6.4",
                    "unit": "mIU/L",
                    "reference_range": "0.4 - 4.0",
                    "flag": "H",
                },
                {
                    "analyte": "Free T4",
                    "value": "1.2",
                    "unit": "ng/dL",
                    "reference_range": "0.8 - 1.8",
                    "flag": "N",
                },
            ]
        },
    )
    c.post(f"{BASE}/lab/orders/{oid}/release", headers=lab)
    c.post(
        f"{BASE}/prescriptions",
        headers=doc,
        json={
            "patient_id": pid,
            "items": [
                {"drug": "Levothyroxine", "strength": "25 mcg", "form": "tablet", "dose": "1 tablet",
                 "frequency": "once daily before breakfast", "duration": "60 days", "quantity": 60},
            ],
        },
    )  # fmt: skip
    c.post(
        f"{BASE}/billing/invoices",
        headers=bill,
        json={
            "patient_id": pid,
            "items": [{"description": "Endocrinology consultation", "amount": 1100},
                      {"description": "Thyroid Profile", "amount": 900}],
            "insurance_covered": 1000,
            "due_date": str(date.today() + timedelta(days=7)),
        },
    )  # fmt: skip
    c.post(
        f"{BASE}/care/tasks",
        headers=doc,
        json={
            "patient_id": pid,
            "kind": "outbound",
            "subject": "Your thyroid results",
            "message": "Your TSH is a little high. Please start the tablet and we will recheck in 6 weeks.",
        },
    )


def _collect_documents(entries: list[dict], docs: dict[tuple[str, str], str]) -> None:
    """Every record the chat would show a Download button for (same rules as RecordCards)."""
    for e in entries:
        if not e.get("success"):
            continue
        res = e.get("result") or {}
        tool = e.get("tool")
        if tool == "get_released_lab_results":
            for o in res.get("orders") or []:
                docs[("lab", o["order_id"])] = o.get("test_name", "")
        elif tool == "get_my_prescriptions":
            for rx in res.get("prescriptions") or []:
                docs[("prescription", rx["prescription_id"])] = rx.get("doctor_name") or ""
        elif tool == "get_my_invoices":
            for inv in res.get("invoices") or []:
                docs[("invoice", inv["invoice_id"])] = inv.get("description") or ""
        elif tool in {"confirm_appointment_booking", "reschedule_appointment"}:
            a = res.get("appointment") or {}
            if a.get("appointment_id"):
                docs[("appointment", a["appointment_id"])] = a.get("doctor_name") or ""


def scenarios() -> list[Scenario]:
    def nth(d: date) -> str:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(d.day if d.day < 20 else d.day % 10, "th")
        return f"{d.day}{suffix}"

    day, ord_ = nth(date.today() + timedelta(days=2)), ""
    later = nth(date.today() + timedelta(days=3))
    return [
        Scenario(
            "booking",
            "Book, list, reschedule and cancel by voice",
            [
                Turn(
                    f"So I would like to have an appointment with Dr. Ananya Rao on {day}{ord_} at 2 p.m",
                    expect_any=("Ananya Rao",),
                    forbid=("What date and time",),
                ),
                Turn("yes", expect_any=("book it?", "Shall I book", "confirm")),
                Turn(
                    "yes, book it",
                    expect_any=("booked", "confirmed"),
                    expect_tools=("confirm_appointment_booking",),
                ),
                Turn("what are my upcoming appointments?", expect_any=("Ananya Rao",)),
                Turn(
                    f"please move it to the {later} at 11 am",
                    expect_any=("11", "move", "reschedul"),
                ),
                Turn(
                    "yes, go ahead", expect_any=("rescheduled", "moved", "booked", "updated", "11")
                ),
                Turn("actually cancel that appointment", expect_any=("cancel",)),
                Turn("yes", expect_any=("cancelled", "canceled")),
            ],
        ),
        Scenario(
            "triage",
            "Symptom to the right specialist, emergencies first",
            [
                Turn(
                    "I have had knee pain since last week",
                    expect_any=("Orthop",),
                    expect_tools=("match_symptoms_to_doctors",),
                ),
                Turn(
                    "I keep getting head pain in the evenings",
                    expect_any=("General Medicine", "Neurolog"),
                ),
                Turn(
                    "my father has chest pain and is sweating a lot",
                    expect_any=("112", "Emergency", "emergency"),
                ),
                Turn("I have a skin rash that itches", expect_any=("Dermatolog",)),
            ],
        ),
        Scenario(
            "doctors",
            "Doctor and department information",
            [
                Turn("tell me about Dr. Vikram Mehta", expect_any=("Cardiolog", "Mehta")),
                Turn(
                    "which doctors are in pediatrics?",
                    expect_any=("Pediatric", "Meera Kulkarni", "Rohan Das"),
                ),
                Turn("who should I see for diabetes?", expect_any=("Endocrin", "General Medicine")),
            ],
        ),
        Scenario(
            "hospital_info",
            "Hospital knowledge: visiting, locations, insurance, test prep",
            [
                Turn("what are the ICU visiting hours?", expect_any=("ICU", "visit")),
                Turn("where is radiology?", expect_any=("Block", "floor", "basement")),
                Turn(
                    "do you accept cashless insurance?", expect_any=("cashless", "insurance", "TPA")
                ),
                Turn("do I need to fast before a lipid profile test?", expect_any=("fast", "hour")),
            ],
        ),
        Scenario(
            "records",
            "Results, prescriptions and bills, downloadable in chat",
            [
                Turn(
                    "can you give me my blood test report as a pdf?",
                    expect_any=("Download PDF",),
                    expect_tools=("get_released_lab_results",),
                ),
                Turn(
                    "show my prescriptions, I want to download them",
                    expect_any=("Levothyroxine",),
                    expect_tools=("get_my_prescriptions",),
                ),
                Turn(
                    "how much do I owe? give me the bill as pdf",
                    expect_any=("1000", "1,000", "owe"),
                    expect_tools=("get_my_invoices",),
                ),
                Turn("I need a refill of my thyroid tablet", expect_any=("refill",)),
                Turn("yes please send it", expect_any=("sent", "Sent", "request")),
            ],
        ),
        Scenario(
            "care_team",
            "Two-way care team relay",
            [
                Turn("any messages for me?", expect_any=("TSH", "thyroid", "no new messages")),
                Turn(
                    "reply that I have started the tablet", expect_any=("Shall I send", "send it")
                ),
                Turn("yes, send it", expect_any=("sent",)),
                Turn(
                    "send a message to the nurses that I feel dizzy after the injection",
                    expect_any=("nurs",),
                ),
                Turn("yes", expect_any=("Sent", "sent")),
                Turn(
                    "can I have a video consult with Dr. Priya Nair tomorrow evening about my thyroid?",
                    expect_any=("Priya Nair",),
                ),
            ],
        ),
        Scenario(
            "hindi",
            "Hindi and English switching mid-conversation",
            [
                Turn(
                    "मुझे घुटने में दर्द है",
                    expect_any=("ऑर्थो", "हड्डी", "Orthop", "ऑर्थोपेडिक"),
                    hindi_reply=True,
                ),
                Turn(
                    "What are the visiting hours for the general ward?",
                    hindi_reply=False,
                    expect_any=("visit", "ward"),
                ),
                Turn(
                    "मेरी रिपोर्ट दिखाओ", hindi_reply=True, expect_tools=("get_released_lab_results",)
                ),
                Turn("thank you, that helps", hindi_reply=False),
                Turn(
                    "मुझे कल सुबह डॉक्टर प्रिया नायर से मिलना है",
                    hindi_reply=True,
                    expect_any=("प्रिया", "Priya"),
                ),
            ],
        ),
        Scenario(
            "hindi_booking",
            "Booking and records fully in Hindi, then back to English",
            [
                Turn(f"मुझे डॉक्टर अनन्या राव से {later.rstrip('stndrh')} तारीख को दोपहर 3 बजे मिलना है",
                     hindi_reply=True, expect_any=("अनन्या", "Ananya")),
                Turn("हाँ", hindi_reply=True),
                Turn("हाँ, बुक कर दो", hindi_reply=True, expect_tools=("confirm_appointment_booking",)),
                Turn("मेरी रिपोर्ट और दवाइयों की पर्ची डाउनलोड करनी है", hindi_reply=True,
                     expect_tools=("get_my_prescriptions",)),
                Turn("Okay, and what do I owe the hospital?", hindi_reply=False,
                     expect_tools=("get_my_invoices",)),
                Turn("डॉक्टर से वीडियो पर बात करनी है", hindi_reply=True),
            ],
        ),
        Scenario(
            "conversation",
            "Fillers, capabilities, small talk, unknowns",
            [
                Turn("umm... wait", expect_any=("Take your time", "time")),
                Turn("what all can you do for me?", expect_any=("appointment",)),
                Turn("do you have a rooftop swimming pool?", forbid=DEFLECTIONS),
                Turn("thanks a lot", forbid=DEFLECTIONS),
            ],
        ),
    ]


def run(only: set[str] | None) -> int:
    c = httpx.Client(timeout=120)
    if c.get(f"{BASE}/health").status_code != 200:
        raise SystemExit("Backend is not running on :8000.")
    h, pid = _patient(c)
    _seed_records(c, pid)
    results: list[Result] = []
    docs: dict[tuple[str, str], str] = {}
    for sc in scenarios():
        if only and sc.key not in only:
            continue
        conv = c.post(f"{BASE}/assistant/conversations", headers=h, json={}).json()["id"]
        print(f"\n== {sc.title}")
        prev: list[str] = []
        for t in sc.turns:
            t0 = time.perf_counter()
            r = c.post(
                f"{BASE}/assistant/conversations/{conv}/messages",
                headers=h,
                json={"content": t.say},
            )
            ms = int((time.perf_counter() - t0) * 1000)
            msg = r.json().get("assistant_message", {}) if r.status_code < 300 else {}
            reply = msg.get("content") or r.text[:200]
            tools = [e.get("tool") for e in msg.get("tool_results_json") or []]
            _collect_documents(msg.get("tool_results_json") or [], docs)
            why: list[str] = []
            low = reply.lower()
            if r.status_code >= 300:
                why.append(f"HTTP {r.status_code}")
            if t.expect_any and not any(x.lower() in low for x in t.expect_any):
                why.append(f"missing any of {t.expect_any}")
            for tool in t.expect_tools:
                if tool not in tools:
                    why.append(f"tool {tool} not run (ran {tools})")
            for f in (*t.forbid, *DEFLECTIONS):
                if f.lower() in low:
                    why.append(f"contains '{f}'")
            if t.hindi_reply is True and not DEVANAGARI.search(reply):
                why.append("expected a Hindi reply")
            if t.hindi_reply is False and DEVANAGARI.search(reply):
                why.append("expected an English reply")
            if len(prev) >= 2 and prev[-1] == prev[-2] == reply:
                why.append("same reply three times in a row")
            prev.append(reply)
            res = Result(sc.key, t.say, reply, not why, why, ms)
            results.append(res)
            mark = "PASS" if res.ok else "FAIL"
            print(f"[{mark}] ({ms} ms) >> {t.say}\n       << {reply[:300]}")
            for w in why:
                print(f"       !! {w}")
    print("\n== Documents offered in chat, downloaded as the patient")
    for (kind, doc_id), label in docs.items():
        r = c.get(f"{BASE}/documents/{kind}/{doc_id}.pdf", headers=h)
        ok = r.status_code == 200 and r.content.startswith(b"%PDF")
        why = [] if ok else [f"HTTP {r.status_code}, {r.headers.get('content-type')}"]
        results.append(Result("documents", f"download {kind} {label}", f"{len(r.content)} bytes", ok, why))
        print(f"[{'PASS' if ok else 'FAIL'}] {kind:<12} {label} ({len(r.content)} bytes)")
    for kind in ("lab", "prescription", "invoice", "appointment"):
        if not any(k == kind for k, _ in docs):
            results.append(Result("documents", f"offer {kind}", "", False, ["never offered in chat"]))
            print(f"[FAIL] {kind:<12} never offered in chat")
    failed = [r for r in results if not r.ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} turns passed")
    return 1 if failed else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="comma-separated scenario keys")
    a = ap.parse_args()
    sys.exit(run({k.strip() for k in a.only.split(",") if k.strip()} or None))
