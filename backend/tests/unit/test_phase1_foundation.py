from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.logging import redact_sensitive_value


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
    assert "X-Request-ID" in response.headers


def test_health_live_and_ready(client: TestClient) -> None:
    live = client.get("/api/v1/health/live")
    assert live.status_code == 200
    assert live.json()["status"] == "ok"

    ready = client.get("/api/v1/health/ready")
    assert ready.status_code == 200
    assert ready.json()["database"] == "connected"


def test_swagger_docs_and_cors_for_frontend(client: TestClient) -> None:
    docs = client.get("/docs")
    assert docs.status_code == 200

    preflight = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_settings_builds_postgres_url_from_env_without_hardcoded_secrets() -> None:
    cfg = Settings(
        _env_file=None,
        POSTGRES_HOST="localhost",
        POSTGRES_PORT=5432,
        POSTGRES_DB="patient_journey",
        POSTGRES_USER="app_user",
        POSTGRES_PASSWORD="sample-test-password",
    )
    assert (
        cfg.resolved_database_url
        == "postgresql+psycopg://app_user:sample-test-password@localhost:5432/patient_journey"
    )


def test_logging_redacts_sensitive_fields() -> None:
    sample = {
        "email": "patient@example.com",
        "password": "my-secret-password",
        "phone": "+1-555-0100",
        "nested": {"authorization": "Bearer abc.def.ghi", "token": "xyz"},
    }
    redacted = redact_sensitive_value(sample)
    assert redacted["email"] == "patient@example.com"
    assert redacted["password"] == "[REDACTED]"
    assert redacted["phone"] == "[REDACTED]"
    assert redacted["nested"]["authorization"] == "[REDACTED]"
    assert redacted["nested"]["token"] == "[REDACTED]"
    assert (
        redact_sensitive_value("Authorization Bearer secret123.token")
        == "Authorization Bearer [REDACTED]"
    )
