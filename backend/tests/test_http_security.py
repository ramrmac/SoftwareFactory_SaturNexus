"""HTTP boundary protections for the local-only API."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app

LOCAL_ORIGIN = "http://localhost:5173"
LOCAL_HOST = "127.0.0.1:8000"
NEW_LOCAL_ORIGIN = "http://localhost:5174"
NEW_LOCAL_HOST = "127.0.0.1:8080"


def _client(*, origin: str | None = LOCAL_ORIGIN) -> TestClient:
    headers = {"Accept": "application/json"}
    if origin is not None:
        headers["Origin"] = origin
    return TestClient(
        app,
        base_url=f"http://{LOCAL_HOST}",
        headers=headers,
        client=("127.0.0.1", 49152),
    )


def _new_client(*, origin: str | None = NEW_LOCAL_ORIGIN) -> TestClient:
    headers = {"Accept": "application/json"}
    if origin is not None:
        headers["Origin"] = origin
    return TestClient(
        app,
        base_url=f"http://{NEW_LOCAL_HOST}",
        headers=headers,
        client=("127.0.0.1", 49153),
    )


def test_new_loopback_host_and_dashboard_origin_allow_health_requests() -> None:
    with _new_client() as client:
        assert client.get("/api/v1/health").status_code == 503
        response = client.options(
            "/api/v1/projects",
            headers={
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == NEW_LOCAL_ORIGIN


@pytest.mark.parametrize(
    ("host", "expected_status"),
    [
        ("attacker.example", 403),
        ("127.0.0.1:8001", 403),
        ("127.0.0.1:not-a-port", 400),
        ("127.0.0.1:8000/path", 400),
    ],
)
def test_untrusted_or_malformed_host_is_rejected(host: str, expected_status: int) -> None:
    with _client() as client:
        response = client.get(
            "/api/v1/health",
            headers={"Host": host},
        )
    assert response.status_code == expected_status


def test_duplicate_host_headers_are_rejected() -> None:
    from app.api.security import host_header_error

    scope = {
        "headers": [
            (b"host", b"127.0.0.1:8000"),
            (b"host", b"localhost:8000"),
        ]
    }

    assert host_header_error(scope) == (
        400,
        "Exactly one valid Host header is required",
    )


@pytest.mark.parametrize("origin", ["https://attacker.example", "null"])
def test_mutating_requests_reject_untrusted_origins(origin: str) -> None:
    with _client() as client:
        response = client.post(
            "/api/v1/projects",
            headers={"Origin": origin},
            json={"name": "Must not be created"},
        )
    assert response.status_code == 403


def test_mutating_request_without_origin_is_rejected() -> None:
    with _client(origin=None) as client:
        response = client.post(
            "/api/v1/projects",
            json={"name": "Must not be created"},
        )
    assert response.status_code == 403


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_all_mutating_methods_require_origin(method: str) -> None:
    with _client(origin=None) as client:
        response = client.request(method, "/api/v1/not-a-route")
    assert response.status_code == 403


def test_new_get_without_origin_is_rejected() -> None:
    with _new_client(origin=None) as client:
        response = client.get("/api/v1/health")
    assert response.status_code == 503


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", f"/api/v1/tasks/{uuid4()}/authorize-execution"),
        ("POST", f"/api/v1/executions/{uuid4()}/run"),
        ("GET", f"/api/v1/executions/{uuid4()}"),
        ("GET", f"/api/v1/tasks/{uuid4()}/executions"),
        ("POST", f"/api/v1/executions/{uuid4()}/review"),
        ("POST", f"/api/v1/projects/{uuid4()}/workspaces"),
        ("GET", f"/api/v1/projects/{uuid4()}/workspaces"),
        ("GET", f"/api/v1/workspaces/{uuid4()}"),
        ("PATCH", f"/api/v1/workspaces/{uuid4()}"),
        ("POST", f"/api/v1/workspaces/{uuid4()}/validate"),
        ("POST", f"/api/v1/workspaces/{uuid4()}/enable"),
        ("POST", f"/api/v1/workspaces/{uuid4()}/disable"),
        ("POST", f"/api/v1/workspaces/{uuid4()}/inventory"),
        ("POST", f"/api/v1/workspaces/{uuid4()}/files/read"),
        ("POST", f"/api/v1/workspaces/{uuid4()}/contexts"),
        ("GET", f"/api/v1/workspace-contexts/{uuid4()}"),
        ("GET", f"/api/v1/tasks/{uuid4()}/workspace-contexts"),
    ],
)
def test_execution_and_workspace_routes_reject_untrusted_hosts(
    method: str, path: str
) -> None:
    with _client() as client:
        response = client.request(
            method,
            path,
            headers={"Host": "attacker.example"},
            json={},
        )
    assert response.status_code == 403


def test_new_context_detail_rejects_external_origin_before_lookup() -> None:
    with _new_client() as client:
        response = client.get(
            f"/api/v1/workspace-contexts/{uuid4()}",
            headers={"Origin": "https://attacker.example"},
        )
    assert response.status_code == 403


def test_new_remote_peer_is_rejected_even_with_local_host_and_origin() -> None:
    with TestClient(
        app,
        base_url=f"http://{NEW_LOCAL_HOST}",
        headers={"Origin": NEW_LOCAL_ORIGIN},
        client=("192.0.2.10", 49153),
    ) as client:
        response = client.get("/api/v1/health")
    assert response.status_code == 403
