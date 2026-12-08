"""Orchestrate a safe local-only PI to Ollama read-only probe."""

from datetime import UTC, datetime
from collections.abc import Callable
import logging
import os
import threading
import tempfile
from pathlib import Path
from time import monotonic
from uuid import uuid4

from app.infrastructure.ai.config import LocalAiConfig
from app.infrastructure.ai.contracts import (
    ComponentStatus,
    LocalAiCapabilities,
    LocalAiHealth,
    LocalAiModelList,
    ProbeStatus,
    ReadOnlyProbeResult,
    TextTaskResult,
)
from app.infrastructure.ai.exceptions import LocalAiError, LocalAiErrorCode
from app.infrastructure.ai.ollama import OllamaClient
from app.infrastructure.ai.pi import (
    PiCli,
    PiRunner,
    create_development_proposal_prompt,
    create_contextual_text_task_prompt,
    create_read_only_probe_prompt,
    create_text_task_prompt,
    extract_development_proposal_result,
    extract_probe_summary,
    extract_text_task_result,
)

logger = logging.getLogger(__name__)
_PROBE_LOCK = threading.Lock()


def _acquire_machine_inference_lock(temp_directory: Path | None):
    """Acquire an OS lock so multiple backend processes cannot infer concurrently."""
    root = temp_directory or Path(tempfile.gettempdir())
    lock_file = (root / "saturn-nexus-local-ai-inference.lock").open("a+b")
    try:
        lock_file.seek(0, os.SEEK_END)
        if lock_file.tell() == 0:
            lock_file.write(b"\0")
            lock_file.flush()
        lock_file.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return lock_file
    except OSError:
        lock_file.close()
        return None


def _release_machine_inference_lock(lock_file) -> None:
    lock_file.seek(0)
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    lock_file.close()


class LocalAiIntegrationService:
    """Provider-neutral Saturn Nexus surface backed by PI and local Ollama."""

    def __init__(
        self,
        config: LocalAiConfig,
        *,
        ollama_client: OllamaClient | None = None,
        pi_runner: PiRunner | None = None,
    ) -> None:
        self._config = config
        self._ollama = ollama_client or OllamaClient(config)
        self._pi = pi_runner or PiCli()

    def check_health(self) -> LocalAiHealth:
        ollama_status = ComponentStatus.UNAVAILABLE
        pi_status = ComponentStatus.UNAVAILABLE
        ollama_version = None
        pi_version = None
        selected_installed = False
        error_code: LocalAiErrorCode | None = None

        try:
            ollama_version = self._ollama.version()
            models = self._ollama.list_models()
            selected_installed = any(
                model.model_id == self._config.model_id for model in models
            )
            ollama_status = ComponentStatus.AVAILABLE
            if not selected_installed:
                error_code = LocalAiErrorCode.MODEL_NOT_FOUND
        except LocalAiError as exc:
            error_code = exc.code

        try:
            runtime = self._pi.resolve(self._config.pi_command)
            pi_version = runtime.version
            pi_status = ComponentStatus.AVAILABLE
        except LocalAiError as exc:
            if error_code is None:
                error_code = exc.code

        available = (
            ollama_status is ComponentStatus.AVAILABLE
            and selected_installed
            and pi_status is ComponentStatus.AVAILABLE
        )
        if available:
            error_code = None
        return LocalAiHealth(
            status=ComponentStatus.AVAILABLE if available else ComponentStatus.UNAVAILABLE,
            ollama_status=ollama_status,
            pi_status=pi_status,
            selected_model=self._config.model_id,
            selected_model_installed=selected_installed,
            ollama_version=ollama_version,
            pi_version=pi_version,
            error_code=error_code,
        )

    def get_capabilities(self) -> LocalAiCapabilities:
        return LocalAiCapabilities()

    def list_available_models(self) -> LocalAiModelList:
        try:
            models = self._ollama.list_models()
            return LocalAiModelList(
                available=True,
                selected_model=self._config.model_id,
                models=models,
            )
        except LocalAiError as exc:
            return LocalAiModelList(
                available=False,
                selected_model=self._config.model_id,
                models=(),
                error_code=exc.code,
            )

    def run_read_only_probe(self) -> ReadOnlyProbeResult:
        run_id = uuid4()
        started_at = datetime.now(UTC)
        started_clock = monotonic()

        if not _PROBE_LOCK.acquire(blocking=False):
            result = self._failure_result(
                run_id,
                started_at,
                started_clock,
                LocalAiErrorCode.EXECUTION_BUSY,
            )
            self._log_result(result)
            return result

        machine_lock = _acquire_machine_inference_lock(self._config.temp_directory)
        if machine_lock is None:
            _PROBE_LOCK.release()
            result = self._failure_result(
                run_id, started_at, started_clock, LocalAiErrorCode.EXECUTION_BUSY
            )
            self._log_result(result)
            return result

        try:
            health = self.check_health()
            if health.status is not ComponentStatus.AVAILABLE:
                result = self._failure_result(
                    run_id,
                    started_at,
                    started_clock,
                    health.error_code or LocalAiErrorCode.OLLAMA_UNAVAILABLE,
                )
                self._log_result(result)
                return result

            runtime = self._pi.resolve(self._config.pi_command)
            execution = self._pi.run_probe(
                runtime,
                self._config,
                create_read_only_probe_prompt(),
            )
            if execution.timed_out:
                raise LocalAiError(LocalAiErrorCode.TIMEOUT, "PI read-only probe timed out")
            if execution.output_limit_exceeded:
                raise LocalAiError(
                    LocalAiErrorCode.OUTPUT_LIMIT_EXCEEDED,
                    "PI output exceeded the configured limit",
                )
            if execution.returncode != 0:
                raise LocalAiError(
                    LocalAiErrorCode.PI_EXECUTION_ERROR,
                    "PI read-only probe returned an error",
                )
            summary = extract_probe_summary(execution.stdout)
            result = self._success_result(run_id, started_at, started_clock, summary)
            self._log_result(result)
            return result
        except LocalAiError as exc:
            result = self._failure_result(run_id, started_at, started_clock, exc.code)
            self._log_result(result)
            return result
        finally:
            _release_machine_inference_lock(machine_lock)
            _PROBE_LOCK.release()

    def run_text_task(self, input_text: str) -> TextTaskResult:
        """Execute one bounded user text transformation; no tools or cloud are available."""
        return self._run_text_task_prompt(lambda: create_text_task_prompt(input_text))

    def run_text_task_with_context(
        self, input_text: str, context_text: str
    ) -> TextTaskResult:
        """Execute a text transformation with a bounded, explicitly selected context."""
        return self._run_text_task_prompt(
            lambda: create_contextual_text_task_prompt(input_text, context_text)
        )

    def run_development_proposal_task(
        self,
        task_title: str,
        task_description: str,
        acceptance_criteria: tuple[str, ...],
        context_text: str,
    ) -> TextTaskResult:
        """Execute a bounded local inference with a fixed structured-proposal prompt."""
        return self._run_text_task_prompt(
            lambda: create_development_proposal_prompt(
                task_title,
                task_description,
                acceptance_criteria,
                context_text,
            ),
            extractor=extract_development_proposal_result,
        )

    def _run_text_task_prompt(
        self,
        prompt_factory: Callable[[], str],
        *,
        extractor: Callable[[str], str] = extract_text_task_result,
    ) -> TextTaskResult:
        run_id = uuid4()
        started_at = datetime.now(UTC)
        started_clock = monotonic()
        try:
            prompt = prompt_factory()
        except (ValueError, UnicodeEncodeError):
            return self._text_failure(run_id, started_at, started_clock, LocalAiErrorCode.INVALID_RESPONSE)
        if not _PROBE_LOCK.acquire(blocking=False):
            return self._text_failure(run_id, started_at, started_clock, LocalAiErrorCode.EXECUTION_BUSY)
        machine_lock = _acquire_machine_inference_lock(self._config.temp_directory)
        if machine_lock is None:
            _PROBE_LOCK.release()
            return self._text_failure(run_id, started_at, started_clock, LocalAiErrorCode.EXECUTION_BUSY)
        try:
            health = self.check_health()
            if health.status is not ComponentStatus.AVAILABLE:
                return self._text_failure(
                    run_id, started_at, started_clock,
                    health.error_code or LocalAiErrorCode.OLLAMA_UNAVAILABLE,
                )
            runtime = self._pi.resolve(self._config.pi_command)
            execution = self._pi.run_text_task(runtime, self._config, prompt)
            if execution.timed_out:
                raise LocalAiError(LocalAiErrorCode.TIMEOUT, "PI text task timed out")
            if execution.output_limit_exceeded:
                raise LocalAiError(LocalAiErrorCode.OUTPUT_LIMIT_EXCEEDED, "PI output exceeded limit")
            if execution.returncode != 0:
                raise LocalAiError(LocalAiErrorCode.PI_EXECUTION_ERROR, "PI text task failed")
            try:
                result_text = extractor(execution.stdout)
            except ValueError as exc:
                raise LocalAiError(LocalAiErrorCode.INVALID_RESPONSE, "PI returned an invalid text result") from exc
            result = TextTaskResult(
                run_id=run_id,
                model_id=self._config.model_id,
                started_at=started_at,
                finished_at=datetime.now(UTC),
                duration_ms=max(0, int((monotonic() - started_clock) * 1_000)),
                status=ProbeStatus.SUCCEEDED,
                result=result_text,
            )
            self._log_text_result(result)
            return result
        except LocalAiError as exc:
            return self._text_failure(run_id, started_at, started_clock, exc.code)
        finally:
            _release_machine_inference_lock(machine_lock)
            _PROBE_LOCK.release()

    def _text_failure(self, run_id, started_at, started_clock, code) -> TextTaskResult:
        result = TextTaskResult(
            run_id=run_id,
            model_id=self._config.model_id,
            started_at=started_at,
            finished_at=datetime.now(UTC),
            duration_ms=max(0, int((monotonic() - started_clock) * 1_000)),
            status=ProbeStatus.FAILED,
            error_code=code,
        )
        self._log_text_result(result)
        return result

    @staticmethod
    def _log_text_result(result: TextTaskResult) -> None:
        logger.info(
            "Local AI text task completed",
            extra={
                "local_ai_run_id": str(result.run_id),
                "local_ai_provider": result.provider,
                "local_ai_model": result.model_id,
                "local_ai_status": result.status.value,
                "local_ai_duration_ms": result.duration_ms,
                "local_ai_error_code": result.error_code.value if result.error_code else None,
            },
        )

    def _success_result(
        self,
        run_id,
        started_at: datetime,
        started_clock: float,
        summary: str,
    ) -> ReadOnlyProbeResult:
        finished = datetime.now(UTC)
        return ReadOnlyProbeResult(
            run_id=run_id,
            model_id=self._config.model_id,
            started_at=started_at,
            finished_at=finished,
            duration_ms=max(0, int((monotonic() - started_clock) * 1_000)),
            status=ProbeStatus.SUCCEEDED,
            summary=summary,
        )

    def _failure_result(
        self,
        run_id,
        started_at: datetime,
        started_clock: float,
        error_code: LocalAiErrorCode,
    ) -> ReadOnlyProbeResult:
        return ReadOnlyProbeResult(
            run_id=run_id,
            model_id=self._config.model_id,
            started_at=started_at,
            finished_at=datetime.now(UTC),
            duration_ms=max(0, int((monotonic() - started_clock) * 1_000)),
            status=ProbeStatus.FAILED,
            error_code=error_code,
        )

    @staticmethod
    def _log_result(result: ReadOnlyProbeResult) -> None:
        logger.info(
            "Local AI read-only probe completed",
            extra={
                "local_ai_run_id": str(result.run_id),
                "local_ai_provider": result.provider,
                "local_ai_model": result.model_id,
                "local_ai_status": result.status.value,
                "local_ai_duration_ms": result.duration_ms,
                "local_ai_error_code": result.error_code.value if result.error_code else None,
            },
        )
