"""Request-boundary checks for the local-only HTTP API."""

from ipaddress import IPv6Address, ip_address
from urllib.parse import urlsplit

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

TRUSTED_LOCAL_API_AUTHORITIES = frozenset(
    {
        "127.0.0.1:8000",
        "localhost:8000",
        "[::1]:8000",
        "127.0.0.1:8080",
        "localhost:8080",
        "[::1]:8080",
    }
)
_TRUSTED_LOCAL_API_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_SAME_ORIGIN_API_ORIGINS = frozenset(
    f"http://{authority}".casefold() for authority in TRUSTED_LOCAL_API_AUTHORITIES
)


def _header_values(scope: Scope, name: bytes) -> list[bytes]:
    return [
        value
        for header_name, value in scope.get("headers", [])
        if header_name.lower() == name
    ]


def loopback_peer_error(scope: Scope) -> tuple[int, str] | None:
    client = scope.get("client")
    if not client or not isinstance(client[0], str):
        return 403, "API access is restricted to loopback clients"
    try:
        address = ip_address(client[0])
    except ValueError:
        return 403, "API access is restricted to loopback clients"
    if isinstance(address, IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    if not address.is_loopback:
        return 403, "API access is restricted to loopback clients"
    return None


def host_header_error(scope: Scope) -> tuple[int, str] | None:
    values = _header_values(scope, b"host")
    if len(values) != 1:
        return 400, "Exactly one valid Host header is required"
    try:
        authority = values[0].decode("ascii")
    except UnicodeDecodeError:
        return 400, "Host header must be a valid local authority"
    if (
        not authority
        or authority != authority.strip()
        or any(ord(character) < 33 or ord(character) > 126 for character in authority)
    ):
        return 400, "Host header must be a valid local authority"
    try:
        parsed = urlsplit(f"//{authority}")
        hostname = parsed.hostname
        _ = parsed.port
    except ValueError:
        return 400, "Host header must be a valid local authority"
    if (
        hostname is None
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path
        or parsed.query
        or parsed.fragment
        or "," in authority
    ):
        return 400, "Host header must be a valid local authority"
    if hostname.casefold() not in _TRUSTED_LOCAL_API_HOSTS:
        return 403, "Host is not an allowed local API authority"
    if authority.casefold() not in TRUSTED_LOCAL_API_AUTHORITIES:
        return 403, "Host is not an allowed local API authority"
    return None


def _origin_error(
    scope: Scope,
    *,
    trusted_origins: frozenset[str],
) -> tuple[int, str] | None:
    values = _header_values(scope, b"origin")
    method = str(scope.get("method", "GET")).upper()
    if len(values) > 1:
        return 400, "Exactly one Origin header is permitted"
    if not values:
        if method not in _SAFE_METHODS:
            return 403, "Mutating requests require a trusted local Origin"
        return None
    try:
        origin = values[0].decode("ascii")
    except UnicodeDecodeError:
        return 400, "Origin header must be valid ASCII"
    if origin.casefold() not in trusted_origins:
        return 403, "Origin is not an allowed local dashboard origin"
    return None


class LocalRequestSecurityMiddleware:
    """Validate peer, authority, and browser origin before routing any HTTP request."""

    def __init__(self, app: ASGIApp, *, trusted_origins: list[str]) -> None:
        self.app = app
        self.trusted_origins = frozenset(
            origin.casefold() for origin in trusted_origins
        ) | _SAME_ORIGIN_API_ORIGINS

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        rejection = (
            loopback_peer_error(scope)
            or host_header_error(scope)
            or _origin_error(scope, trusted_origins=self.trusted_origins)
        )
        if rejection is not None:
            status_code, detail = rejection
            response = JSONResponse(
                status_code=status_code,
                content={"detail": detail},
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)
