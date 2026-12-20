import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.mark.parametrize("scheme", ["postgresql", "postgres", "postgresql+psycopg"])
def test_managed_postgres_uses_the_installed_driver(scheme):
    settings = Settings(DATABASE_URL=f"{scheme}://postgres.example.test/app")
    assert settings.resolved_database_url == "postgresql+psycopg://postgres.example.test/app"


def test_scheduled_maintenance_requires_the_scheduler_secret(test_settings, monkeypatch):
    calls = []
    monkeypatch.setattr("app.main.run_scheduled_maintenance", lambda: calls.append("ran"))
    settings = test_settings.model_copy(update={"VERCEL": True, "CRON_SECRET": "test-cron-secret"})
    with TestClient(create_app(settings)) as client:
        url = "/api/v1/internal/scheduled-maintenance"
        bad = client.get(url, headers={"Authorization": "Bearer invalid"})
        assert bad.status_code == 401
        assert not calls
        ok = client.get(url, headers={"Authorization": "Bearer test-cron-secret"})
        assert ok.json() == {"completed": True}
        assert calls == ["ran"]
