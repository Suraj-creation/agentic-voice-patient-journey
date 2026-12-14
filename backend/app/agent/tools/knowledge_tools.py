from typing import Any

from pydantic import BaseModel, Field

from app.agent.policies import ActionRiskTier
from app.agent.tool_registry import RegisteredTool, ToolExecutionContext
from app.modules.auth.models import UserRole
from app.modules.rag.ingestion import KnowledgeIngestionService
from app.modules.rag.retriever import RAGRetriever

ALL_AUTHENTICATED_ROLES = (
    UserRole.PATIENT,
    UserRole.RECEPTIONIST,
    UserRole.DOCTOR,
    UserRole.ADMIN,
)


class KnowledgeSearchInput(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    top_k: int | None = Field(default=None, ge=1, le=10)
    min_similarity: float | None = Field(default=None, ge=0.0, le=1.0)


class KnowledgeSearchOutput(BaseModel):
    summary: str
    sufficient_evidence: bool
    top_similarity: float
    citations: list[dict[str, Any]]


def _run_rag_search(
    ctx: ToolExecutionContext, args: KnowledgeSearchInput, *, category_hint: str
) -> KnowledgeSearchOutput:
    KnowledgeIngestionService.ensure_seeded(
        ctx.db, embedding_provider=ctx.embedding_provider
    )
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
