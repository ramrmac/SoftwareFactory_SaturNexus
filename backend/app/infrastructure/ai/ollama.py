"""Small loopback-only Ollama HTTP client using the Python standard library."""

from datetime import datetime
import json
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from app.infrastructure.ai.config import LocalAiConfig
from app.infrastructure.ai.contracts import LocalAiModel
from app.infrastructure.ai.exceptions import LocalAiError, LocalAiErrorCode

MAX_OLLAMA_RESPONSE_BYTES = 1_048_576


class JsonGetter(Protocol):
    def get_json(self, url: str, timeout: float) -> dict[str, Any]: ...


class LoopbackJsonClient:
    """GET JSON without system proxy settings or external destinations."""

    def get_json(self, url: str, timeout: float) -> dict[str, Any]:
        request = Request(url, headers={"Accept": "application/json"}, method="GET")
        opener = build_opener(ProxyHandler({}))
        try:
            with opener.open(request, timeout=timeout) as response:
                raw = response.read(MAX_OLLAMA_RESPONSE_BYTES + 1)
        except (TimeoutError, URLError, HTTPError, OSError) as exc:
            if isinstance(exc, TimeoutError) or (
                isinstance(exc, URLError) and isinstance(exc.reason, TimeoutError)
            ):
                code = LocalAiErrorCode.TIMEOUT
                message = "Ollama request timed out"
            else:
                code = LocalAiErrorCode.OLLAMA_UNAVAILABLE
                message = "Ollama local endpoint is unavailable"
            raise LocalAiError(code, message) from exc

        if len(raw) > MAX_OLLAMA_RESPONSE_BYTES:
            raise LocalAiError(
                LocalAiErrorCode.INVALID_RESPONSE,
                "Ollama response exceeded the configured response limit",
            )
        try:
            decoded = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise LocalAiError(
                LocalAiErrorCode.INVALID_RESPONSE,
                "Ollama returned invalid JSON",
            ) from exc
        if not isinstance(decoded, dict):
            raise LocalAiError(
                LocalAiErrorCode.INVALID_RESPONSE,
                "Ollama returned an unexpected response shape",
            )
        return decoded


class OllamaClient:
    """Read health, version, and model metadata from a validated loopback URL."""

    def __init__(self, config: LocalAiConfig, http: JsonGetter | None = None) -> None:
        self._config = config
        self._http = http or LoopbackJsonClient()

    def version(self) -> str:
        body = self._http.get_json(
            f"{self._config.ollama_base_url}/api/version",
            self._config.ollama_timeout_seconds,
        )
        version = body.get("version")
        if not isinstance(version, str) or not version:
            raise LocalAiError(
                LocalAiErrorCode.INVALID_RESPONSE,
                "Ollama version response was invalid",
            )
        return version

    def list_models(self) -> tuple[LocalAiModel, ...]:
        body = self._http.get_json(
            f"{self._config.ollama_base_url}/api/tags",
            self._config.ollama_timeout_seconds,
        )
        raw_models = body.get("models")
        if not isinstance(raw_models, list):
            raise LocalAiError(
                LocalAiErrorCode.INVALID_RESPONSE,
                "Ollama model list response was invalid",
            )

        models: list[LocalAiModel] = []
        for raw in raw_models:
            if not isinstance(raw, dict):
                raise LocalAiError(
                    LocalAiErrorCode.INVALID_RESPONSE,
                    "Ollama model metadata was invalid",
                )
            name = raw.get("name") or raw.get("model")
            size = raw.get("size", 0)
            modified_at = raw.get("modified_at")
            if not isinstance(name, str) or not name or not isinstance(size, int) or size < 0:
                raise LocalAiError(
                    LocalAiErrorCode.INVALID_RESPONSE,
                    "Ollama model metadata was invalid",
                )
            modified = None
            if isinstance(modified_at, str):
                try:
                    modified = datetime.fromisoformat(modified_at.replace("Z", "+00:00"))
                except ValueError:
                    modified = None
            models.append(
                LocalAiModel(
                    model_id=name,
                    size_bytes=size,
                    modified_at=modified,
                    selected=name == self._config.model_id,
                )
            )
        return tuple(sorted(models, key=lambda model: model.model_id.casefold()))
