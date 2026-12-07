"""Validated local-only AI configuration derived from SATURN_* settings."""

from dataclasses import dataclass
from pathlib import Path
import re
from urllib.parse import urlsplit

from app.core.config import Settings
from app.infrastructure.ai.exceptions import LocalAiError, LocalAiErrorCode

_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_MODEL_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_COMMAND_NAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")


@dataclass(frozen=True, slots=True)
class LocalAiConfig:
    ollama_base_url: str
    model_id: str
    ollama_timeout_seconds: float
    pi_command: str
    pi_timeout_seconds: float
    temp_directory: Path | None
    max_output_bytes: int

    @classmethod
    def from_settings(cls, settings: Settings) -> "LocalAiConfig":
        base_url = settings.local_ai_ollama_base_url.strip().rstrip("/")
        try:
            parsed = urlsplit(base_url)
            hostname = (parsed.hostname or "").lower()
            valid_url = (
                parsed.scheme == "http"
                and hostname in _LOCAL_HOSTS
                and parsed.username is None
                and parsed.password is None
                and parsed.path in ("", "/")
                and not parsed.query
                and not parsed.fragment
                and parsed.port is not None
            )
        except ValueError:
            valid_url = False
        if not valid_url:
            raise LocalAiError(
                LocalAiErrorCode.CONFIGURATION_ERROR,
                "Ollama URL must be an unauthenticated HTTP loopback address",
            )

        model_id = settings.local_ai_model.strip()
        if (
            not _MODEL_ID_PATTERN.fullmatch(model_id)
            or ":cloud" in model_id.casefold()
        ):
            raise LocalAiError(
                LocalAiErrorCode.CONFIGURATION_ERROR,
                "Selected model identifier is not a supported local model ID",
            )

        command = settings.local_ai_pi_command.strip()
        if not command or "\x00" in command or "\r" in command or "\n" in command:
            raise LocalAiError(
                LocalAiErrorCode.CONFIGURATION_ERROR,
                "PI command must name one executable without arguments",
            )
        if Path(command).name.casefold() not in {"pi", "pi.cmd", "pi.bat", "pi.exe"}:
            raise LocalAiError(
                LocalAiErrorCode.CONFIGURATION_ERROR,
                "PI command must resolve to an executable named pi",
            )
        if not Path(command).is_absolute() and not _COMMAND_NAME_PATTERN.fullmatch(command):
            raise LocalAiError(
                LocalAiErrorCode.CONFIGURATION_ERROR,
                "PI command must be an executable name or absolute path",
            )

        temp_directory = settings.local_ai_temp_directory
        if temp_directory is not None and (
            not temp_directory.is_absolute() or not temp_directory.is_dir()
        ):
            raise LocalAiError(
                LocalAiErrorCode.CONFIGURATION_ERROR,
                "Configured temporary directory must already exist and be absolute",
            )

        return cls(
            ollama_base_url=base_url,
            model_id=model_id,
            ollama_timeout_seconds=settings.local_ai_ollama_timeout_seconds,
            pi_command=command,
            pi_timeout_seconds=settings.local_ai_pi_timeout_seconds,
            temp_directory=temp_directory,
            max_output_bytes=settings.local_ai_max_output_bytes,
        )
