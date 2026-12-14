from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import check_db_readiness, get_db

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("", summary="Application and database health check")
def health_check(db: Annotated[Session, Depends(get_db)]) -> JSONResponse:
    """Verify FastAPI service liveness and database connectivity."""
    settings = get_settings()
    try:
        db_info = check_db_readiness(db)
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "status": "ok",
                "service": settings.APP_NAME,
                "environment": settings.ENVIRONMENT,
                **db_info,
            },
        )
    except Exception as exc:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "degraded",
                "service": settings.APP_NAME,
                "environment": settings.ENVIRONMENT,
                "database": "disconnected",
                "detail": str(exc),
            },
        )


@router.get("/live", summary="Liveness probe")
def health_live() -> dict[str, str]:
    settings = get_settings()
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "environment": settings.ENVIRONMENT,
    }


@router.get("/ready", summary="Readiness probe")
def health_ready(db: Annotated[Session, Depends(get_db)]) -> JSONResponse:
    return health_check(db)
