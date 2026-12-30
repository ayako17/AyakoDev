import operator
from typing import get_args, get_type_hints

import pytest
from pydantic import ValidationError

from ayakodev.contracts import (
    AgentState,
    EvidenceCheckResult,
    FaultConfig,
    FaultType,
    SelectionMetrics,
    TestResult as ResultModel,
    TestStatus as StatusEnum,
)


def test_fault_config_accepts_valid_values() -> None:
    config = FaultConfig(
        fault_type=FaultType.TIMEOUT,
        target_test_id="tests/test_bootstrap.py::test_build_app_returns_usable_fastapi_app",
        timeout_seconds=1.5,
        reason="injected timeout",
    )
    assert config.timeout_seconds == 1.5
    assert FaultConfig(fault_type=FaultType.NONE).timeout_seconds is None


def test_fault_config_rejects_extra_fields_and_invalid_timeouts() -> None:
    with pytest.raises(ValidationError):
        FaultConfig.model_validate({"fault_type": "NONE", "unexpected": True})
    with pytest.raises(ValidationError, match="TIMEOUT requires timeout_seconds"):
        FaultConfig(fault_type=FaultType.TIMEOUT)
    with pytest.raises(ValidationError):
        FaultConfig(fault_type=FaultType.TIMEOUT, timeout_seconds=0)


def test_result_and_evidence_round_trip_as_json() -> None:
    result = ResultModel(
        execution_id="run-1",
        test_id="test-1",
        status=StatusEnum.PASSED,
        duration_ms=12.5,
        exit_code=0,
        stdout_summary="passed",
        stderr_summary="",
        raw_artifact_path="artifacts/run-1.json",
    )
    evidence = EvidenceCheckResult(
        is_valid=True,
        checked_execution_ids=["run-1"],
        missing_or_mismatched=[],
        reason="verified",
    )

    assert ResultModel.model_validate_json(result.model_dump_json()) == result
    assert EvidenceCheckResult.model_validate_json(evidence.model_dump_json()) == evidence
    assert result.model_dump(mode="json")["status"] == "PASSED"


@pytest.mark.parametrize("field,value", [("precision", 1.01), ("recall", -0.01), ("f1", 1.01)])
def test_selection_metrics_reject_out_of_range(field: str, value: float) -> None:
    metrics = {
        "expected_test_ids": ["test-1"],
        "selected_test_ids": ["test-1"],
        "precision": 1.0,
        "recall": 1.0,
        "f1": 1.0,
    }
    metrics[field] = value
    with pytest.raises(ValidationError):
        SelectionMetrics.model_validate(metrics)


def test_agent_state_adds_test_results() -> None:
    annotation = get_type_hints(AgentState, include_extras=True)["test_results"]
    assert get_args(annotation) == (list[ResultModel], operator.add)
