"""Run a single AyakoCat test in an isolated Python subprocess."""

import os
import subprocess
import time
from pathlib import Path
from uuid import uuid4

from .contracts import FaultConfig, FaultType, TestResult, TestStatus


MAX_SUMMARY_CHARS = 2048
BAD_JSON_MARKER = "{malformed-json"


def _summary(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    if len(value) > MAX_SUMMARY_CHARS:
        return value[: MAX_SUMMARY_CHARS - 1] + "…"
    return value


def _test_command(cat_python: str, repo_root: Path, test_id: str) -> list[str]:
    path_text, *selectors = test_id.split("::")
    path = Path(path_text)
    if path.suffix == ".py" and path.name.startswith("test_"):
        relative_path = path.relative_to(repo_root) if path.is_absolute() else path
        module = ".".join(relative_path.with_suffix("").parts)
        unittest_id = ".".join((module, *selectors))
        return [cat_python, "-B", "-m", "unittest", unittest_id]
    if path.suffix == ".py" and not selectors:
        return [cat_python, "-B", test_id]
    return [cat_python, "-B", "-m", "unittest", test_id]


def run_cat_test(
    cat_python: str | Path,
    repo_root: str | Path,
    test_id: str,
    fault_config: FaultConfig,
) -> TestResult:
    """Run a script or unittest ID; injected faults apply only to their target."""
    execution_id = str(uuid4())
    python = str(cat_python)
    fault_applies = fault_config.target_test_id is None or fault_config.target_test_id == test_id
    fault = fault_config.fault_type if fault_applies else FaultType.NONE
    timeout = fault_config.timeout_seconds if fault_applies else None
    if fault is FaultType.TIMEOUT:
        command = [python, "-B", "-c", "import time\nwhile True: time.sleep(1)"]
    elif fault is FaultType.TEST_FAILED:
        command = [python, "-B", "-c", "import sys; sys.stderr.write('INJECTED_TEST_FAILURE\\n'); sys.exit(1)"]
    elif fault is FaultType.BAD_JSON:
        command = [python, "-B", "-c", f"print({BAD_JSON_MARKER!r})"]
    else:
        command = _test_command(python, Path(repo_root), test_id)

    started = time.perf_counter()
    environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        completed = subprocess.run(
            command,
            cwd=repo_root,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            env=environment,
        )
        status = TestStatus.PASSED if completed.returncode == 0 else TestStatus.FAILED
        return TestResult(
            execution_id=execution_id,
            test_id=test_id,
            status=status,
            duration_ms=(time.perf_counter() - started) * 1000,
            exit_code=completed.returncode,
            stdout_summary=_summary(completed.stdout),
            stderr_summary=_summary(completed.stderr),
        )
    except subprocess.TimeoutExpired as error:
        return TestResult(
            execution_id=execution_id,
            test_id=test_id,
            status=TestStatus.TIMEOUT,
            duration_ms=(time.perf_counter() - started) * 1000,
            exit_code=None,
            stdout_summary=_summary(error.stdout),
            stderr_summary=_summary(error.stderr),
        )
    except OSError as error:
        return TestResult(
            execution_id=execution_id,
            test_id=test_id,
            status=TestStatus.ERROR,
            duration_ms=(time.perf_counter() - started) * 1000,
            exit_code=None,
            stderr_summary=_summary(str(error)),
        )


class CatSubprocessAdapter:
    """Bind interpreter and repository while keeping faults local to each run."""

    def __init__(self, cat_python: str | Path, repo_root: str | Path) -> None:
        self.cat_python = cat_python
        self.repo_root = repo_root

    def run_test(self, test_id: str, fault_config: FaultConfig) -> TestResult:
        return run_cat_test(self.cat_python, self.repo_root, test_id, fault_config)
