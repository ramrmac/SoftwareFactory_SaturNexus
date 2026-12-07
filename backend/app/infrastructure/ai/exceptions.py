"""Safe, typed failures for the local AI integration."""

from enum import StrEnum


class LocalAiErrorCode(StrEnum):
    CONFIGURATION_ERROR = "configuration_error"
    OLLAMA_UNAVAILABLE = "ollama_unavailable"
    MODEL_NOT_FOUND = "model_not_found"
    PI_NOT_INSTALLED = "pi_not_installed"
    PI_EXECUTION_ERROR = "pi_execution_error"
    TIMEOUT = "timeout"
    INVALID_RESPONSE = "invalid_response"
    OUTPUT_LIMIT_EXCEEDED = "output_limit_exceeded"
    EXECUTION_BUSY = "execution_busy"


class LocalAiError(RuntimeError):
    """A local integration failure whose public code does not expose internals."""

    def __init__(self, code: LocalAiErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
