"""Local AI adapter tests use doubles or temporary isolated directories."""

import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.routes import local_ai as local_ai_routes
from app.core.config import Settings
from app.infrastructure.ai.config import LocalAiConfig
from app.infrastructure.ai.contracts import (
    ComponentStatus,
    LocalAiHealth,
    LocalAiModel,
    LocalAiModelList,
    ProbeStatus,
)
from app.infrastructure.ai.exceptions import LocalAiError, LocalAiErrorCode
from app.infrastructure.ai.pi import PiCli, PiExecution, PiRuntime
from app.infrastructure.ai.service import LocalAiIntegrationService
from app.main import app


class StubOllama:
    def __init__(self, *, available: bool = True, models: tuple[LocalAiModel, ...] | None = None) -> None:
        self.available = available
        self.models = models or (
            LocalAiModel(model_id="qwen3.5:4b", size_bytes=3_300_000_000, selected=True),
        )

    def version(self) -> str:
        if not self.available:
            raise LocalAiError(LocalAiErrorCode.OLLAMA_UNAVAILABLE, "test failure")
        return "0.40.21"

    def list_models(self) -> tuple[LocalAiModel, ...]:
        if not self.available:
            raise LocalAiError(LocalAiErrorCode.OLLAMA_UNAVAILABLE, "test failure")
        return self.models


class StubPi:
    def __init__(self, execution: PiExecution | None = None, *, available: bool = True) -> None:
        self.execution = execution or PiExecution(
            returncode=0,
            stdout="Saturn Nexus keeps task management separate from execution.\nSATURN_NEXUS_LOCAL_PROBE_OK\n",
            stderr="",
        )
        self.available = available
        self.last_prompt = ""

    def resolve(self, _command: str) -> PiRuntime:
        if not self.available:
            raise LocalAiError(LocalAiErrorCode.PI_NOT_INSTALLED, "test failure")
        return PiRuntime(executable="pi-test", prefix_args=(), version="1.7.0")

    def run_probe(self, _runtime: PiRuntime, _config: LocalAiConfig, prompt: str) -> PiExecution:
        self.last_prompt = prompt
        return self.execution


def _config(tmp_path: Path, **overrides: object) -> LocalAiConfig:
    values: dict[str, object] = {"local_ai_temp_directory": tmp_path}
    values.update(overrides)
    return LocalAiConfig.from_settings(Settings(**values))


def _service(
    tmp_path: Path,
    *,
    ollama: StubOllama | None = None,
    pi: StubPi | None = None,
) -> LocalAiIntegrationService:
    return LocalAiIntegrationService(
        _config(tmp_path),
        ollama_client=ollama or StubOllama(),  # type: ignore[arg-type]
        pi_runner=pi or StubPi(),
    )


def test_config_requires_loopback_and_rejects_cloud_models(tmp_path: Path) -> None:
    assert _config(tmp_path).ollama_base_url == "http://127.0.0.1:11434"
    with pytest.raises(LocalAiError) as external:
        _config(tmp_path, local_ai_ollama_base_url="https://api.ollama.com")
    assert external.value.code is LocalAiErrorCode.CONFIGURATION_ERROR
    with pytest.raises(LocalAiError):
        _config(tmp_path, local_ai_model="qwen3.5:4b:cloud")
    with pytest.raises(LocalAiError):
        _config(tmp_path, local_ai_pi_command="python")
    with pytest.raises(LocalAiError):
        _config(tmp_path, local_ai_temp_directory=tmp_path / "missing")


def test_ollama_health_and_installed_models_are_typed(tmp_path: Path) -> None:
    service = _service(tmp_path)
    health = service.check_health()
    models = service.list_available_models()
    assert health.status is ComponentStatus.AVAILABLE
    assert health.ollama_version == "0.40.21"
    assert health.pi_version == "1.7.0"
    assert health.selected_model_installed is True
    assert models.available is True
    assert models.models[0].model_id == "qwen3.5:4b"


def test_ollama_unavailable_is_distinguished(tmp_path: Path) -> None:
    service = _service(tmp_path, ollama=StubOllama(available=False))
    health = service.check_health()
    models = service.list_available_models()
    assert health.status is ComponentStatus.UNAVAILABLE
    assert health.error_code is LocalAiErrorCode.OLLAMA_UNAVAILABLE
    assert models.available is False
    assert models.error_code is LocalAiErrorCode.OLLAMA_UNAVAILABLE


def test_missing_selected_model_is_distinguished(tmp_path: Path) -> None:
    ollama = StubOllama(models=(LocalAiModel(model_id="another-local-model", size_bytes=1),))
    health = _service(tmp_path, ollama=ollama).check_health()
    assert health.ollama_status is ComponentStatus.AVAILABLE
    assert health.selected_model_installed is False
    assert health.error_code is LocalAiErrorCode.MODEL_NOT_FOUND


def test_pi_not_installed_is_distinguished(tmp_path: Path) -> None:
    health = _service(tmp_path, pi=StubPi(available=False)).check_health()
    assert health.ollama_status is ComponentStatus.AVAILABLE
    assert health.pi_status is ComponentStatus.UNAVAILABLE
    assert health.error_code is LocalAiErrorCode.PI_NOT_INSTALLED


def test_successful_probe_returns_normalized_result_and_no_reasoning(tmp_path: Path) -> None:
    pi = StubPi()
    result = _service(tmp_path, pi=pi).run_read_only_probe()
    assert result.status is ProbeStatus.SUCCEEDED
    assert result.summary == "Saturn Nexus keeps task management separate from execution."
    assert result.run_id
    assert result.duration_ms >= 0
    assert result.error_code is None
    assert "SATURN_NEXUS_LOCAL_PROBE_OK" in pi.last_prompt
    assert "--" not in pi.last_prompt


def test_pi_execution_error_is_publicly_sanitized(tmp_path: Path) -> None:
    pi = StubPi(PiExecution(returncode=2, stdout="", stderr="SECRET=do-not-return"))
    result = _service(tmp_path, pi=pi).run_read_only_probe()
    assert result.status is ProbeStatus.FAILED
    assert result.error_code is LocalAiErrorCode.PI_EXECUTION_ERROR
    assert result.summary is None
    assert "SECRET" not in result.model_dump_json()


def test_pi_timeout_and_invalid_response_are_distinguished(tmp_path: Path) -> None:
    timed_out = StubPi(PiExecution(returncode=-9, stdout="", stderr="", timed_out=True))
    timeout_result = _service(tmp_path, pi=timed_out).run_read_only_probe()
    assert timeout_result.error_code is LocalAiErrorCode.TIMEOUT

    invalid = StubPi(PiExecution(returncode=0, stdout="No marker", stderr=""))
    invalid_result = _service(tmp_path, pi=invalid).run_read_only_probe()
    assert invalid_result.error_code is LocalAiErrorCode.INVALID_RESPONSE

    reasoning = StubPi(
        PiExecution(
            returncode=0,
            stdout="<think>private reasoning</think>\nSummary\nSATURN_NEXUS_LOCAL_PROBE_OK\n",
            stderr="",
        )
    )
    reasoning_result = _service(tmp_path, pi=reasoning).run_read_only_probe()
    assert reasoning_result.error_code is LocalAiErrorCode.INVALID_RESPONSE
    assert "private reasoning" not in reasoning_result.model_dump_json()


def test_output_limit_is_distinguished(tmp_path: Path) -> None:
    pi = StubPi(PiExecution(returncode=-9, stdout="", stderr="", output_limit_exceeded=True))
    result = _service(tmp_path, pi=pi).run_read_only_probe()
    assert result.error_code is LocalAiErrorCode.OUTPUT_LIMIT_EXCEEDED


def test_pi_process_uses_temp_profile_local_model_no_tools_and_cleans_up(
    tmp_path: Path,
) -> None:
    fake_pi = tmp_path / "fake_pi.py"
    fake_pi.write_text(
        "import json, os, pathlib, sys\n"
        "args=sys.argv[1:]\n"
        "agent=pathlib.Path(args[args.index('--agent-dir')+1])\n"
        "config=json.loads((agent/'models.json').read_text())\n"
        "cwd=pathlib.Path.cwd()\n"
        "(cwd/'created-inside-temp.txt').write_text('only temporary')\n"
        "result={'cwd':str(cwd),'providers':list(config['providers']),"
        "'baseUrl':config['providers']['ollama']['baseUrl'],"
        "'modelIds':[m['id'] for m in config['providers']['ollama']['models']],"
        "'noTools':'--no-tools' in args,'noExtensions':'--no-extensions' in args,"
        "'noMcp':'--no-mcp' in args,'offline':'--offline' in args,"
        "'noContext':'--no-context-files' in args,"
        "'cloudKeyPresent':'OPENROUTER_API_KEY' in os.environ,"
        "'proxyPresent':'HTTPS_PROXY' in os.environ}\n"
        "print(json.dumps(result))\n",
        encoding="utf-8",
    )
    config = _config(tmp_path)
    runtime = PiRuntime(sys.executable, (str(fake_pi),), "test")
    execution = PiCli().run_probe(runtime, config, "fixed test prompt")
    observed = json.loads(execution.stdout)
    work_dir = Path(observed["cwd"])
    assert execution.returncode == 0
    assert observed["providers"] == ["ollama"]
    assert observed["baseUrl"] == "http://127.0.0.1:11434/v1"
    assert observed["modelIds"] == ["qwen3.5:4b"]
    assert observed["noTools"] and observed["noExtensions"] and observed["noMcp"]
    assert observed["offline"] and observed["noContext"]
    assert not observed["cloudKeyPresent"] and not observed["proxyPresent"]
    assert work_dir.is_relative_to(tmp_path)
    assert not work_dir.exists()
    assert not (tmp_path / "created-inside-temp.txt").exists()
    assert not (Path(__file__).resolve().parents[1] / "created-inside-temp.txt").exists()


def test_pi_process_timeout_and_bounded_output(tmp_path: Path) -> None:
    slow = tmp_path / "slow_pi.py"
    slow.write_text("import time; time.sleep(5)\n", encoding="utf-8")
    timeout_config = _config(tmp_path, local_ai_pi_timeout_seconds=0.2)
    timeout_execution = PiCli().run_probe(
        PiRuntime(sys.executable, (str(slow),), "test"),
        timeout_config,
        "fixed prompt",
    )
    assert timeout_execution.timed_out

    noisy = tmp_path / "noisy_pi.py"
    noisy.write_text("print('X' * 10000)\n", encoding="utf-8")
    limited_config = _config(tmp_path, local_ai_max_output_bytes=1_024)
    output_execution = PiCli().run_probe(
        PiRuntime(sys.executable, (str(noisy),), "test"),
        limited_config,
        "fixed prompt",
    )
    assert output_execution.output_limit_exceeded
    assert len(output_execution.stdout.encode("utf-8")) <= 1_024


def test_capabilities_forbid_tools_projects_and_cloud_fallback(tmp_path: Path) -> None:
    capabilities = _service(tmp_path).get_capabilities()
    assert capabilities.tool_execution_enabled is False
    assert capabilities.project_file_access_enabled is False
    assert capabilities.cloud_fallback_enabled is False


def test_diagnostic_api_is_read_only_and_does_not_expose_run_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class ApiDouble:
        def check_health(self) -> LocalAiHealth:
            return LocalAiHealth(
                status=ComponentStatus.AVAILABLE,
                ollama_status=ComponentStatus.AVAILABLE,
                pi_status=ComponentStatus.AVAILABLE,
                selected_model="qwen3.5:4b",
                selected_model_installed=True,
            )

        def list_available_models(self) -> LocalAiModelList:
            return LocalAiModelList(
                available=True,
                selected_model="qwen3.5:4b",
                models=(LocalAiModel(model_id="qwen3.5:4b", size_bytes=1),),
            )

    monkeypatch.setattr(local_ai_routes, "_service", lambda: ApiDouble())
    client = TestClient(
        app,
        base_url="http://127.0.0.1:8000",
        headers={"Origin": "http://localhost:5173"},
        client=("127.0.0.1", 49152),
    )
    assert client.get("/api/v1/local-ai/health").json()["status"] == "available"
    assert client.get("/api/v1/local-ai/models").json()["models"][0]["model_id"] == "qwen3.5:4b"
    assert client.post("/api/v1/local-ai/probe").status_code == 404
