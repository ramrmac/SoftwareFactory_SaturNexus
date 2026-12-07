"""Health route behavior."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_service_status_and_version() -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "Saturn Nexus API",
        "version": "0.1.0",
    }
