import asyncio
import contextlib
import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from secrets import compare_digest

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, request_id_ctx
from app.modules.admin.router import router as admin_router
from app.modules.ai_assistant.router import router as assistant_router
from app.modules.appointments.router import router as appointments_router
from app.modules.auth.router import router as auth_router
from app.modules.billing.router import router as billing_router
from app.modules.care.router import router as care_router
from app.modules.departments.router import router as departments_router
from app.modules.discharge.router import router as discharge_router
from app.modules.doctors.router import router as doctors_router
from app.modules.documents.router import router as documents_router
from app.modules.followups.router import router as followups_router
from app.modules.health.router import router as health_router
from app.modules.journeys.router import router as journeys_router
from app.modules.lab.router import router as lab_router
from app.modules.navigation.router import router as hospital_map_router
from app.modules.notifications.router import router as notifications_router
from app.modules.notifications.scheduler import notification_poll_loop, run_scheduled_maintenance
from app.modules.observability.router import router as observability_router
from app.modules.patients.router import router as patients_router
from app.modules.pharmacy.router import router as pharmacy_router
from app.modules.queue.router import router as queue_router
from app.modules.rag.router import router as rag_router
from app.modules.registrations.router import router as registrations_router
from app.modules.visits.router import router as visits_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application startup and shutdown lifecycle."""
    settings: Settings = getattr(app.state, "settings", None) or get_settings()
    logger.info(
        "Application starting",
        extra={
            "extra_data": {
                "environment": settings.ENVIRONMENT,
                "api_prefix": settings.API_V1_PREFIX,
            }
        },
    )
    scheduler_task: asyncio.Task[None] | None = None
    if settings.ENVIRONMENT != "test" and not settings.VERCEL:
        scheduler_task = asyncio.create_task(notification_poll_loop())
    yield
    if scheduler_task is not None:
        scheduler_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await scheduler_task
    logger.info("Application shutting down")


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    """Construct and configure the FastAPI modular monolith application."""
    settings = custom_settings or get_settings()
    configure_logging(settings.LOG_LEVEL)

    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )
    app.state.settings = settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],  # PDF filenames for cross-origin downloads
    )

    @app.middleware("http")
    async def request_context_middleware(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        trace_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_ctx.set(trace_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            response.headers["X-Request-ID"] = trace_id
            logger.info(
                "HTTP request completed",
                extra={
                    "extra_data": {
                        "method": request.method,
                        "path": request.url.path,
                        "status_code": response.status_code,
                        "duration_ms": elapsed_ms,
                    }
                },
            )
            return response
        finally:
            request_id_ctx.reset(token)

    register_exception_handlers(app)

    api_prefix = settings.API_V1_PREFIX
    if settings.CRON_SECRET:
        @app.get(f"{api_prefix}/internal/scheduled-maintenance", include_in_schema=False)
        def scheduled_maintenance(request: Request) -> dict[str, bool]:
            expected = f"Bearer {settings.CRON_SECRET}".encode()
            provided = request.headers.get("Authorization", "").encode()
            if not compare_digest(provided, expected):
                raise HTTPException(status_code=401, detail="Invalid scheduler authorization.")
            run_scheduled_maintenance()
            return {"completed": True}

    app.include_router(health_router, prefix=api_prefix)
    app.include_router(auth_router, prefix=api_prefix)
    app.include_router(patients_router, prefix=api_prefix)
    app.include_router(departments_router, prefix=api_prefix)
    app.include_router(doctors_router, prefix=api_prefix)
    app.include_router(hospital_map_router, prefix=api_prefix)
    app.include_router(appointments_router, prefix=api_prefix)
    app.include_router(registrations_router, prefix=api_prefix)
    app.include_router(journeys_router, prefix=api_prefix)
    app.include_router(visits_router, prefix=api_prefix)
    app.include_router(queue_router, prefix=api_prefix)
    app.include_router(discharge_router, prefix=api_prefix)
    app.include_router(followups_router, prefix=api_prefix)
    app.include_router(notifications_router, prefix=api_prefix)
    app.include_router(assistant_router, prefix=api_prefix)
    app.include_router(rag_router, prefix=api_prefix)
    app.include_router(admin_router, prefix=api_prefix)
    app.include_router(observability_router, prefix=api_prefix)
    app.include_router(care_router, prefix=api_prefix)
    app.include_router(lab_router, prefix=api_prefix)
    app.include_router(pharmacy_router, prefix=api_prefix)
    app.include_router(billing_router, prefix=api_prefix)
    app.include_router(documents_router, prefix=api_prefix)

    return app


app = create_app()
