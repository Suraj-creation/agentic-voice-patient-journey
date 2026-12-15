from collections.abc import Generator
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, get_settings
from app.core.rate_limit import ai_rate_limiter
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app


@pytest.fixture(autouse=True)
def _default_offline_llm_provider(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Keep all tests deterministic and offline: the developer's .env (Azure) must not leak in."""
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("VOICE_PROVIDER", "mock")
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    get_settings.cache_clear()
    try:
        yield
    finally:
        get_settings.cache_clear()


FIXED_NOW = datetime(2026, 12, 14, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _fixed_now(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin booking 'now' so hard-coded 2026-12-xx dates stay in the future."""
    monkeypatch.setattr("app.modules.appointments.service._utcnow", lambda: FIXED_NOW)


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        ENVIRONMENT="test",
        DATABASE_URL="sqlite+pysqlite:///:memory:",
        CORS_ORIGINS="http://localhost:5173",
        JWT_SECRET_KEY="test-only-secret-key-with-at-least-32-characters",
    )


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    ai_rate_limiter.reset()
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def client(
    test_settings: Settings,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("VOICE_PROVIDER", "mock")
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    get_settings.cache_clear()
    app = create_app(test_settings)

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()
