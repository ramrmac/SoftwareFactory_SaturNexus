"""Health route behavior."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app

BACKEND_ROOT = Path(__file__).resolve().parents[1]

client = TestClient(
    app,
    base_url="http://127.0.0.1:8000",
    headers={"Origin": "http://localhost:5173"},
    client=("127.0.0.1", 49152),
)


def test_health_returns_service_status_and_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_path = tmp_path / "health.sqlite3"
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(database_path))
    get_settings.cache_clear()
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    command.upgrade(config, "head")

    with TestClient(
        app,
        base_url="http://127.0.0.1:8000",
        headers={"Origin": "http://localhost:5173"},
        client=("127.0.0.1", 49152),
    ) as healthy_client:
        response = healthy_client.get("/api/v1/health")

        assert response.status_code == 200
        assert response.json() == {
            "status": "ok",
            "service": "Saturn Nexus API",
            "version": "0.1.0",
        }
        assert app.state.database is not None
    assert app.state.database is None


def test_lifespan_refuses_missing_persistence_without_creating_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_path = tmp_path / "missing.sqlite3"
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(database_path))
    get_settings.cache_clear()

    with TestClient(
        app,
        base_url="http://127.0.0.1:8000",
        headers={"Origin": "http://localhost:5173"},
        client=("127.0.0.1", 49152),
    ) as unavailable_client:
        assert unavailable_client.get("/api/v1/health").status_code == 503

    assert not database_path.exists()
