"""Branded A4 PDFs (reportlab) for released lab results, prescriptions and invoices."""

from datetime import date, datetime
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.hospital_time import hospital_tz, to_hospital
from app.modules.patients.models import Patient
from app.scripts.seed_directory import HOSPITAL_NAME

TEAL = colors.HexColor("#0f766e")
INK = colors.HexColor("#0f172a")
MUTED = colors.HexColor("#64748b")
LINE = colors.HexColor("#e2e8f0")
BAND = colors.HexColor("#f1f5f9")
RED_BG, AMBER_BG = colors.HexColor("#fee2e2"), colors.HexColor("#fef3c7")

_base = ParagraphStyle("base", fontName="Helvetica", fontSize=9, leading=12, textColor=INK)
_muted = ParagraphStyle("muted", parent=_base, textColor=MUTED, fontSize=8)
_title = ParagraphStyle("title", parent=_base, fontName="Helvetica-Bold", fontSize=18, leading=22)
_cell = ParagraphStyle("cell", parent=_base, fontSize=8.5, leading=11)
_head = ParagraphStyle("head", parent=_cell, fontName="Helvetica-Bold", textColor=colors.white)
_right = ParagraphStyle("right", parent=_cell, alignment=2)


def _p(text: object, style: ParagraphStyle = _cell) -> Paragraph:
    return Paragraph(escape("" if text is None or text == "" else str(text)) or "-", style)


def _fmt_dt(dt: datetime | None) -> str:
    return to_hospital(dt).strftime("%d %b %Y, %H:%M") if dt else "-"


def _fmt_d(d: date | None) -> str:
    return d.strftime("%d %b %Y") if d else "-"


def _inr(n: int) -> str:
    return f"INR {n:,}"


def _draw_page(canvas, doc) -> None:
    w, h = A4
    canvas.saveState()
    # logo mark: teal rounded square with white cross
    x, y, s = 18 * mm, h - 26 * mm, 11 * mm
    canvas.setFillColor(TEAL)
    canvas.roundRect(x, y, s, s, 2 * mm, stroke=0, fill=1)
    canvas.setFillColor(colors.white)
    arm, t = 6.4 * mm, 2.2 * mm
    cx, cy = x + s / 2, y + s / 2
    canvas.rect(cx - arm / 2, cy - t / 2, arm, t, stroke=0, fill=1)
    canvas.rect(cx - t / 2, cy - arm / 2, t, arm, stroke=0, fill=1)
    canvas.setFillColor(INK)
    canvas.setFont("Helvetica-Bold", 14)
    canvas.drawString(x + s + 4 * mm, y + 3.2 * mm, HOSPITAL_NAME)
    canvas.setStrokeColor(TEAL)
    canvas.setLineWidth(1.2)
    canvas.line(18 * mm, h - 30 * mm, w - 18 * mm, h - 30 * mm)
    # footer
    now = datetime.now(hospital_tz()).strftime("%d %b %Y")
    canvas.setStrokeColor(LINE)
    canvas.setLineWidth(0.6)
    canvas.line(18 * mm, 16 * mm, w - 18 * mm, 16 * mm)
    canvas.setFillColor(MUTED)
    canvas.setFont("Helvetica", 7.5)
    canvas.drawString(
        18 * mm,
        11 * mm,
        f"Generated from the patient portal on {now} (Asia/Kolkata). "
        "This document reflects records released to the patient.",
    )
    canvas.drawRightString(w - 18 * mm, 11 * mm, f"Page {doc.page}")
    canvas.restoreState()


def _table(rows: list[list], widths: list[float], extra: list | None = None) -> Table:
    t = Table(rows, colWidths=widths, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), TEAL),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINE),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                *(extra or []),
            ]
        )
    )
    return t


def _kv(pairs: list[tuple[str, str]]) -> Table:
    rows = [[_p(k, _muted), _p(v, _base)] for k, v in pairs]
    t = Table(rows, colWidths=[38 * mm, 136 * mm])
    t.setStyle(
        TableStyle([("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)])
    )
    return t


def _render(patient: Patient, title: str, body: list) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=38 * mm,
        bottomMargin=24 * mm,
        title=f"{title} - {HOSPITAL_NAME}",
        author=HOSPITAL_NAME,
    )
    info = [
        ("Patient", f"{patient.first_name} {patient.last_name}"),
        ("Patient ID", patient.patient_code),
    ]
    if patient.date_of_birth:
        info.append(("Date of birth", _fmt_d(patient.date_of_birth)))
    story = [_p(title, _title), Spacer(1, 3 * mm), _kv(info), Spacer(1, 5 * mm), *body]
    doc.build(story, onFirstPage=_draw_page, onLaterPages=_draw_page)
    return buf.getvalue()


def lab_pdf(patient: Patient, order) -> bytes:
    rows = [[_p(h, _head) for h in ("Analyte", "Result", "Unit", "Reference range", "Flag")]]
    extra = []
    for i, r in enumerate(order.results, start=1):
        flag = (r.flag or "").strip()
        rows.append(
            [_p(r.analyte), _p(r.value), _p(r.unit), _p(r.reference_range), _p(flag.upper())]
        )
        fl = flag.lower()
        if fl in ("high", "h", "critical", "critical high", "critical low"):
            extra.append(("BACKGROUND", (0, i), (-1, i), RED_BG))
        elif fl in ("low", "l"):
            extra.append(("BACKGROUND", (0, i), (-1, i), AMBER_BG))
    meta = _kv(
        [
            ("Test", order.test_name),
            ("Ordering doctor", order.ordering_doctor_name or "-"),
            ("Released", _fmt_dt(order.released_at)),
        ]
    )
    widths = [54 * mm, 30 * mm, 22 * mm, 40 * mm, 28 * mm]
    return _render(
        patient, "Laboratory Report", [meta, Spacer(1, 5 * mm), _table(rows, widths, extra)]
    )


def prescription_pdf(patient: Patient, rx) -> bytes:
    rows = [
        [
            _p(h, _head)
            for h in ("Medicine", "Strength / Form", "Dose", "Frequency", "Duration", "Qty")
        ]
    ]
    for it in rx.items:
        sf = " ".join(x for x in (it.strength, it.form) if x)
        rows.append(
            [_p(it.drug), _p(sf), _p(it.dose), _p(it.frequency), _p(it.duration), _p(it.quantity)]
        )
    pairs = [
        ("Prescribing doctor", rx.doctor_name or "-"),
        ("Issued", _fmt_dt(rx.issued_at)),
        ("Status", rx.status.value.replace("_", " ").title()),
    ]
    if rx.pharmacy_note:
        pairs.append(("Pharmacy note", rx.pharmacy_note))
    widths = [44 * mm, 32 * mm, 24 * mm, 28 * mm, 28 * mm, 18 * mm]
    return _render(patient, "Prescription", [_kv(pairs), Spacer(1, 5 * mm), _table(rows, widths)])


def invoice_pdf(patient: Patient, inv) -> bytes:
    rows = [
        [_p("Description", _head), _p("Amount", ParagraphStyle("hr", parent=_head, alignment=2))]
    ]
    rows += [[_p(i.description), _p(_inr(i.amount), _right)] for i in inv.items]
    items = _table(rows, [134 * mm, 40 * mm])
    totals = Table(
        [
            [_p("Total", _base), _p(_inr(inv.total), _right)],
            [_p("Insurance covered", _base), _p(_inr(inv.insurance_covered), _right)],
            [
                _p("Patient due", ParagraphStyle("b", parent=_base, fontName="Helvetica-Bold")),
                _p(
                    _inr(inv.patient_due),
                    ParagraphStyle("br", parent=_right, fontName="Helvetica-Bold"),
                ),
            ],
        ],
        colWidths=[134 * mm, 40 * mm],
    )
    totals.setStyle(
        TableStyle(
            [("LINEABOVE", (0, 2), (-1, 2), 0.8, TEAL), ("BACKGROUND", (0, 2), (-1, 2), BAND)]
        )
    )
    pairs = [
        ("Invoice date", _fmt_dt(inv.created_at)),
        ("Status", inv.status.value.replace("_", " ").title()),
        ("Due date", _fmt_d(inv.due_date)),
    ]
    note = _p("Payable at the hospital billing counter.", _base)
    return _render(
        patient, "Invoice", [_kv(pairs), Spacer(1, 5 * mm), items, totals, Spacer(1, 5 * mm), note]
    )


def appointment_pdf(patient: Patient, appt) -> bytes:
    """Appointment slip: who, when, where, and what to do on arrival (hospital policy text)."""
    doc = appt.doctor
    dept = doc.department if doc is not None else None
    where = (doc.room if doc is not None else None) or (dept.floor_location if dept else None)
    pairs = [
        ("Doctor", doc.full_name if doc is not None else "-"),
        ("Department", dept.name if dept is not None else "-"),
        ("Date and time", _fmt_dt(appt.scheduled_at) + " (hospital time)"),
        ("Duration", f"{appt.duration_minutes} minutes"),
        ("Where", where or "-"),
        ("Status", appt.status.value.replace("_", " ").title()),
        ("Reference", str(appt.id)[:8].upper()),
    ]
    if appt.reason_for_visit:
        pairs.append(("Reason for visit", appt.reason_for_visit))
    notes = [
        "Please arrive 15 minutes early for your first visit so registration and check-in are "
        "completed. There is a 15-minute grace period.",
        "Bring a photo ID, this slip, and any previous reports or prescriptions.",
        "Need to change the time? Ask the Care Assistant, or call the front desk.",
    ]
    body = [_kv(pairs), Spacer(1, 6 * mm)] + [_p(f"- {n}", _base) for n in notes]
    return _render(patient, "Appointment Confirmation", body)
