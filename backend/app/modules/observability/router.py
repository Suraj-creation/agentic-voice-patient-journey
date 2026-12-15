from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import require_roles
from app.db.session import get_db
from app.modules.auth.models import User, UserRole
from app.modules.observability.schemas import TraceRead, TraceSummary
from app.modules.observability.service import TraceService

router = APIRouter(prefix="/admin/traces", tags=["Admin"])

Admin = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
Db = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[TraceRead], summary="Recent agent turn traces")
def list_traces(
    _admin: Admin,
    db: Db,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    intent: Annotated[str | None, Query()] = None,
    outcome: Annotated[str | None, Query()] = None,
    failed_only: Annotated[bool, Query()] = False,
) -> list[TraceRead]:
    return TraceService.list_recent(
        db, limit=limit, intent=intent, outcome=outcome, failed_only=failed_only
    )


@router.get("/summary", response_model=TraceSummary, summary="Agent traces, last 24h")
def traces_summary(_admin: Admin, db: Db) -> TraceSummary:
    return TraceService.summary(db)
