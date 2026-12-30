import json
import sys
from pathlib import Path
from uuid import UUID

import pytest

from ayakodev.cat_adapter import BAD_JSON_MARKER, MAX_SUMMARY_CHARS, CatSubprocessAdapter, run_cat_test
from ayakodev.contracts import FaultConfig, FaultType, TestResult as ResultModel, TestStatus as StatusEnum


ROOT = Path(__file__).resolve().parents[1]
STUB_ID = "tests/fixtures/gesture_stub.py"


def test_normal_stub_execution() -> None:
    result = run_cat_test(sys.executable, ROOT, STUB_ID, FaultConfig(fault_type=FaultType.NONE))

    assert isinstance(result, ResultModel)
    assert result.status is StatusEnum.PASSED
    assert result.exit_code == 0
    assert result.test_id == STUB_ID
    assert result.duration_ms >= 0
    assert UUID(result.execution_id)
    assert json.loads(result.stdout_summary)["name"] == "palm"


def test_normal_unittest_execution(tmp_path: Path) -> None:
    (tmp_path / "test_example.py").write_text(
        "import unittest\nclass ExampleTest(unittest.TestCase):\n"
        "    def test_ok(self):\n        self.assertTrue(True)\n",
        encoding="utf-8",
    )
    test_id = "test_example.ExampleTest.test_ok"

    result = run_cat_test(sys.executable, tmp_path, test_id, FaultConfig(fault_type=FaultType.NONE))

    assert result.status is StatusEnum.PASSED
    assert result.exit_code == 0
    assert "Ran 1 test" in result.stderr_summary

    pytest_style_id = "test_example.py::ExampleTest::test_ok"
    from_node_id = run_cat_test(
        sys.executable, tmp_path, pytest_style_id, FaultConfig(fault_type=FaultType.NONE)
    )
    assert from_node_id.status is StatusEnum.PASSED
    assert from_node_id.test_id == pytest_style_id


def test_timeout_fault() -> None:
    result = run_cat_test(
        sys.executable,
        ROOT,
        STUB_ID,
        FaultConfig(fault_type=FaultType.TIMEOUT, target_test_id=STUB_ID, timeout_seconds=0.05),
    )

    assert result.status is StatusEnum.TIMEOUT
    assert result.exit_code is None


def test_failed_fault() -> None:
    result = run_cat_test(sys.executable, ROOT, STUB_ID, FaultConfig(fault_type=FaultType.TEST_FAILED))

    assert result.status is StatusEnum.FAILED
    assert result.exit_code == 1
    assert "INJECTED_TEST_FAILURE" in result.stderr_summary


def test_bad_json_fault() -> None:
    result = run_cat_test(sys.executable, ROOT, STUB_ID, FaultConfig(fault_type=FaultType.BAD_JSON))

    assert result.status is StatusEnum.PASSED
    assert result.exit_code == 0
    assert result.stdout_summary.strip() == BAD_JSON_MARKER
    with pytest.raises(json.JSONDecodeError):
        json.loads(result.stdout_summary)


def test_per_call_fault_isolation() -> None:
    adapter = CatSubprocessAdapter(sys.executable, ROOT)
    targeted_fault = FaultConfig(fault_type=FaultType.TEST_FAILED, target_test_id=STUB_ID)

    failed = adapter.run_test(STUB_ID, targeted_fault)
    normal = adapter.run_test(STUB_ID, FaultConfig(fault_type=FaultType.NONE))
    untargeted = adapter.run_test("tests/fixtures/gesture_stub.py", FaultConfig(
        fault_type=FaultType.TEST_FAILED, target_test_id="other-test"
    ))

    assert [result.status for result in (failed, normal, untargeted)] == [
        StatusEnum.FAILED,
        StatusEnum.PASSED,
        StatusEnum.PASSED,
    ]
    assert len({failed.execution_id, normal.execution_id, untargeted.execution_id}) == 3
    assert targeted_fault.fault_type is FaultType.TEST_FAILED


def test_output_is_decoded_and_bounded(tmp_path: Path) -> None:
    (tmp_path / "noisy.py").write_text(
        "import sys\nsys.stdout.buffer.write(b'\\xff' + b'x' * 5000)\n"
        "sys.stderr.buffer.write(b'\\xff' + b'y' * 5000)\n",
        encoding="utf-8",
    )

    result = run_cat_test(sys.executable, tmp_path, "noisy.py", FaultConfig(fault_type=FaultType.NONE))

    assert result.status is StatusEnum.PASSED
    assert result.stdout_summary.startswith("�")
    assert result.stderr_summary.startswith("�")
    assert len(result.stdout_summary) == MAX_SUMMARY_CHARS
    assert len(result.stderr_summary) == MAX_SUMMARY_CHARS
