"""Health route behavior."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(
    app,
    base_url="http://127.0.0.1:8000",
    headers={"Origin": "http://localhost:5173"},
    client=("127.0.0.1", 49152),
)


def test_health_returns_service_status_and_version() -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "Saturn Nexus API",
        "version": "0.1.0",
    }
