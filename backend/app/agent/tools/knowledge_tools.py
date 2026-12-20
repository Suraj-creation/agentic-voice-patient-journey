from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agent.policies import ActionRiskTier
from app.agent.tool_registry import RegisteredTool, ToolExecutionContext
from app.modules.auth.models import UserRole
from app.modules.rag import topics as kb_topics
from app.modules.rag.ingestion import KnowledgeIngestionService
from app.modules.rag.lexical import tokenize
from app.modules.rag.models import KnowledgeChunk, KnowledgeDocument
from app.modules.rag.retriever import RAGRetriever

ALL_AUTHENTICATED_ROLES = (
    UserRole.PATIENT,
    UserRole.RECEPTIONIST,
    UserRole.DOCTOR,
    UserRole.ADMIN,
)


class KnowledgeSearchInput(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    top_k: int | None = Field(default=None, ge=1, le=10)
    min_similarity: float | None = Field(default=None, ge=0.0, le=1.0)


class KnowledgeSearchOutput(BaseModel):
    summary: str
    sufficient_evidence: bool
    top_similarity: float
    citations: list[dict[str, Any]]


# Topic slug -> keywords (matched on stemmed tokens, plus whole phrases) used to route a question.
TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "about_hospital": (
        "about",
        "hospital",
        "overview",
        "contact",
        "switchboard",
        "phone",
        "address",
        "email",
        "website",
        "service",
        "who are you",
    ),
    "facilities_and_visiting": (
        "visit",
        "visitor",
        "icu",
        "nicu",
        "ward",
        "parking",
        "park",
        "cafeteria",
        "canteen",
        "food court",
        "atm",
        "wheelchair",
        "wifi",
        "wi-fi",
        "lost",
        "found",
        "accessib",
        "lift",
        "elevator",
        "restroom",
        "toilet",
        "prayer",
        "gate pass",
        "badge",
    ),
    "emergency_and_urgent_care": (
        "emergency",
        "er",
        "urgent",
        "ambulance",
        "112",
        "108",
        "chest pain",
        "breathing",
        "breathless",
        "stroke",
        "bleeding",
        "unconscious",
        "seizure",
        "accident",
        "poison",
        "trauma",
        "red flag",
        "casualty",
        "triage",
        "snake",
    ),
    "registration_and_records": (
        "register",
        "registration",
        "uhid",
        "abha",
        "aadhaar",
        "document",
        "id proof",
        "new patient",
        "returning",
        "record",
        "medical record",
        "copy of",
        "minor",
        "privacy",
        "consent",
        "mrn",
        "patient id",
    ),
    "appointments_and_consultations": (
        "appointment",
        "book",
        "reschedule",
        "cancel",
        "late",
        "teleconsult",
        "video",
        "phone",
        "callback",
        "call back",
        "second opinion",
        "consult",
        "slot",
        "token",
        "queue",
        "walk-in",
        "walk in",
        "no show",
    ),
    "departments_and_services": (
        "department",
        "cardiology",
        "heart",
        "orthopedic",
        "orthopaedic",
        "bone",
        "joint",
        "pediatric",
        "paediatric",
        "child",
        "dermatology",
        "skin",
        "neurology",
        "ent",
        "ear",
        "nose",
        "throat",
        "gynecology",
        "gynaecology",
        "obstetric",
        "pregnan",
        "ophthalmology",
        "eye",
        "gastro",
        "stomach",
        "pulmonology",
        "lung",
        "endocrin",
        "diabetes",
        "thyroid",
        "nephrology",
        "kidney",
        "urology",
        "psychiatry",
        "mental",
        "dental",
        "dentist",
        "tooth",
        "physio",
        "rehab",
        "radiology",
        "floor",
        "block",
        "where is",
        "located",
        "speciality",
        "specialty",
        "treat",
    ),
    "nursing_and_inpatient": (
        "admission",
        "admit",
        "inpatient",
        "ward",
        "room",
        "bed",
        "nurse",
        "nurse call",
        "meal",
        "diet",
        "attendant",
        "bystander",
        "what to bring",
        "pack",
        "stay",
        "overnight",
        "surgery",
    ),
    "laboratory_and_diagnostics": (
        "lab",
        "laboratory",
        "test",
        "blood",
        "sample",
        "fasting",
        "cbc",
        "lipid",
        "glucose",
        "hba1c",
        "thyroid",
        "lft",
        "kft",
        "urine",
        "x-ray",
        "xray",
        "ultrasound",
        "scan",
        "ct",
        "mri",
        "ecg",
        "echo",
        "tmt",
        "report",
        "result",
        "diagnostic",
        "prepare",
        "prep",
    ),
    "pharmacy": (
        "pharmacy",
        "medicine",
        "medication",
        "prescription",
        "refill",
        "tablet",
        "drug",
        "chemist",
        "return medicine",
        "home delivery",
    ),
    "billing_insurance_payments": (
        "bill",
        "billing",
        "payment",
        "pay",
        "insurance",
        "cashless",
        "tpa",
        "reimburse",
        "claim",
        "refund",
        "estimate",
        "upi",
        "card",
        "cash",
        "invoice",
        "receipt",
        "cost",
        "fee",
        "charge",
        "price",
        "deposit",
        "co-pay",
        "copay",
        "financial counsel",
    ),
    "discharge_and_follow_up": (
        "discharge",
        "discharged",
        "summary",
        "follow-up",
        "follow up",
        "followup",
        "review visit",
        "go home",
        "warning sign",
        "return to hospital",
    ),
    "patient_rights_and_feedback": (
        "right",
        "grievance",
        "complaint",
        "feedback",
        "interpreter",
        "language",
        "hindi",
        "kannada",
        "consent",
        "privacy",
        "confidential",
        "suggestion",
        "ombudsman",
        "dignity",
    ),
}


def suggest_topics(question: str, *, limit: int = 2) -> list[str]:
    """Map a free-text question to up to `limit` topic slugs by keyword overlap (best first)."""
    text = question.lower()
    q_tokens = set(tokenize(question))
    scored: list[tuple[float, str]] = []
    for topic, keywords in TOPIC_KEYWORDS.items():
        score = 0.0
        for kw in keywords:
            if " " in kw or "-" in kw or len(kw) <= 2:
                hit = f" {kw} " in f" {text} " if len(kw) <= 2 else kw in text
            else:
                hit = kw in q_tokens or any(t.startswith(kw) for t in q_tokens if len(kw) >= 5)
            if hit:
                score += 1.0 + 0.1 * len(kw.split())
        if score:
            scored.append((score, topic))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [topic for _, topic in scored[:limit]]


class HospitalKnowledgeInput(BaseModel):
    topic: str = Field(
        min_length=2,
        max_length=64,
        description="Topic slug, e.g. facilities_and_visiting. A plain question also works.",
    )


class HospitalKnowledgeOutput(BaseModel):
    found: bool
    topic: str | None = None
    title: str | None = None
    text: str = ""
    sources: list[str] = Field(default_factory=list)
    available_topics: list[str] = Field(default_factory=list)


def _handle_get_hospital_knowledge(
    ctx: ToolExecutionContext, args: HospitalKnowledgeInput
) -> HospitalKnowledgeOutput:
    slugs = kb_topics.topic_slugs()
    wanted = args.topic.strip().lower().replace(" ", "_").replace("-", "_")
    if wanted not in slugs:
        # The model may pass a question or an approximate name: route it by keywords.
        wanted = next((t for t in suggest_topics(args.topic, limit=1) if t in slugs), "")
    if not wanted:
        return HospitalKnowledgeOutput(found=False, available_topics=slugs)
    KnowledgeIngestionService.ensure_seeded(ctx.db, embedding_provider=ctx.embedding_provider)
    # The topic fallback follows the same approval rules as ranked retrieval.
    rows = ctx.db.execute(
        select(KnowledgeDocument.title, KnowledgeChunk.content)
        .join(KnowledgeChunk, KnowledgeChunk.document_id == KnowledgeDocument.id)
        .where(
            KnowledgeDocument.category == wanted,
            KnowledgeDocument.is_approved_source.is_(True),
            KnowledgeDocument.source_key.startswith(f"{wanted}/"),
        )
        .order_by(KnowledgeDocument.source_key, KnowledgeChunk.chunk_index)
    ).all()
    if not rows:
        return HospitalKnowledgeOutput(found=False, available_topics=slugs)
    return HospitalKnowledgeOutput(
        found=True,
        topic=wanted,
        title=kb_topics.humanize(wanted),
        text="\n\n".join(content for _, content in rows),
        sources=list(dict.fromkeys(title for title, _ in rows)),
        available_topics=slugs,
    )


def _run_rag_search(
    ctx: ToolExecutionContext, args: KnowledgeSearchInput, *, category_hint: str
) -> KnowledgeSearchOutput:
    KnowledgeIngestionService.ensure_seeded(ctx.db, embedding_provider=ctx.embedding_provider)
    query_text = args.query.strip()
    citations, top_sim, sufficient = RAGRetriever.retrieve(
        ctx.db,
        query=query_text,
        embedding_provider=ctx.embedding_provider,
        top_k=args.top_k,
        min_similarity=args.min_similarity,
    )
    citation_dicts = [c.model_dump(mode="json") for c in citations]
    summary = (
        f"Retrieved {len(citation_dicts)} grounded {category_hint} source(s)."
        if sufficient
        else f"Insufficient {category_hint} evidence found in the knowledge base."
    )
    return KnowledgeSearchOutput(
        summary=summary,
        sufficient_evidence=sufficient,
        top_similarity=top_sim,
        citations=citation_dicts,
    )


def _handle_search_hospital_faq(
    ctx: ToolExecutionContext, args: KnowledgeSearchInput
) -> KnowledgeSearchOutput:
    return _run_rag_search(ctx, args, category_hint="hospital FAQ")


def _handle_search_hospital_policies(
    ctx: ToolExecutionContext, args: KnowledgeSearchInput
) -> KnowledgeSearchOutput:
    return _run_rag_search(ctx, args, category_hint="hospital policy")


def build_knowledge_tools() -> list[RegisteredTool]:
    """Build RAG-grounded hospital FAQ and policy lookup tools."""
    return [
        RegisteredTool(
            name="get_hospital_knowledge",
            category="knowledge",
            description=(
                "Load the full approved hospital information for one topic. Topics: "
                + ", ".join(TOPIC_KEYWORDS)
                + ". Use for visiting hours, parking, emergency guidance, registration, "
                "appointments and teleconsults, departments and locations, inpatient stay, lab "
                "test preparation, pharmacy, billing and insurance, discharge, patient rights. "
                "Answer only from the returned text and name the sources."
            ),
            activity_label="Looking up hospital information...",
            input_schema=HospitalKnowledgeInput,
            output_schema=HospitalKnowledgeOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_get_hospital_knowledge,
        ),
        RegisteredTool(
            name="search_hospital_faq",
            category="knowledge",
            description=(
                "Search approved hospital FAQs, visiting hours, and department directions."
            ),
            activity_label="Searching hospital FAQs...",
            input_schema=KnowledgeSearchInput,
            output_schema=KnowledgeSearchOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_search_hospital_faq,
        ),
        RegisteredTool(
            name="search_hospital_policies",
            category="knowledge",
            description=(
                "Search approved hospital registration, appointment, billing, and discharge "
                "policies."
            ),
            activity_label="Checking hospital policies...",
            input_schema=KnowledgeSearchInput,
            output_schema=KnowledgeSearchOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_search_hospital_policies,
        ),
    ]
