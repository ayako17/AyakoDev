import re
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from ayakodev.bootstrap import build_app
from ayakodev.cat_adapter import BAD_JSON_MARKER, CatSubprocessAdapter, run_cat_test
from ayakodev.contracts import (
    EvidenceCheckResult,
    FaultConfig,
    FaultType,
    TestResult as ResultModel,
    TestStatus as StatusEnum,
)
from ayakodev.graph import DEFAULT_TEST_ID, evaluate_regression, run_request


ROOT = Path(__file__).resolve().parents[1]
UUID_PATTERN = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")


def _result(execution_id: str, test_id: str = DEFAULT_TEST_ID, status: StatusEnum = StatusEnum.PASSED) -> ResultModel:
    return ResultModel(
        execution_id=execution_id,
        test_id=test_id,
        status=status,
        duration_ms=1.0,
        exit_code=0,
    )


def _evidence(*execution_ids: str) -> EvidenceCheckResult:
    return EvidenceCheckResult(is_valid=True, checked_execution_ids=list(execution_ids))


def test_missing_evidence_is_degraded() -> None:
    assert evaluate_regression(None, [DEFAULT_TEST_ID], [_result("run-1")]) == ("DEGRADED", False)
    invalid = EvidenceCheckResult(is_valid=False, checked_execution_ids=["run-1"])
    assert evaluate_regression(invalid, [DEFAULT_TEST_ID], [_result("run-1")]) == ("DEGRADED", False)


def test_empty_current_results_are_degraded() -> None:
    assert evaluate_regression(_evidence(), [DEFAULT_TEST_ID], []) == ("DEGRADED", False)


def test_incomplete_or_wrong_test_selection_is_degraded() -> None:
    one = _result("run-1")
    assert evaluate_regression(_evidence("run-1"), [DEFAULT_TEST_ID, "second"], [one]) == (
        "DEGRADED", False
    )
    wrong = [_result("run-1"), _result("run-2")]
    assert evaluate_regression(_evidence("run-1", "run-2"), [DEFAULT_TEST_ID, "second"], wrong) == (
        "DEGRADED", False
    )


def test_blank_or_duplicate_execution_id_is_degraded() -> None:
    assert evaluate_regression(_evidence(""), [DEFAULT_TEST_ID], [_result("")]) == (
        "DEGRADED", False
    )
    duplicate = [_result("run-1"), _result("run-1", "second")]
    assert evaluate_regression(
        _evidence("run-1", "run-1"), [DEFAULT_TEST_ID, "second"], duplicate
    ) == ("DEGRADED", False)


def test_checked_execution_ids_must_match_current_results() -> None:
    assert evaluate_regression(_evidence("other"), [DEFAULT_TEST_ID], [_result("run-1")]) == (
        "DEGRADED", False
    )
    assert evaluate_regression(_evidence("run-1", "run-1"), [DEFAULT_TEST_ID], [_result("run-1")]) == (
        "DEGRADED", False
    )


def test_valid_statuses_and_unknown_status() -> None:
    assert evaluate_regression(_evidence("run-1"), [DEFAULT_TEST_ID], [_result("run-1")]) == (
        "PASSED", True
    )
    for status in (StatusEnum.FAILED, StatusEnum.ERROR, StatusEnum.TIMEOUT):
        assert evaluate_regression(
            _evidence("run-1"), [DEFAULT_TEST_ID], [_result("run-1", status=status)]
        ) == ("FAILED", False)
    unknown = ResultModel.model_construct(
        execution_id="run-1", test_id=DEFAULT_TEST_ID, status="UNKNOWN", duration_ms=1.0
    )
    assert evaluate_regression(_evidence("run-1"), [DEFAULT_TEST_ID], [unknown]) == (
        "DEGRADED", False
    )


def test_bad_json_without_retry_is_degraded() -> None:
    state = run_request(
        "check", FaultConfig(fault_type=FaultType.BAD_JSON), max_retries=0,
        cat_python=sys.executable, repo_root=ROOT,
    )
    assert (state["verdict"], state["regression_passed"], state["retry_count"]) == (
        "DEGRADED", False, 0
    )
    assert len(state["test_results"]) == 1
    assert state["test_results"][0].stdout_summary.strip() == BAD_JSON_MARKER


def test_fault_statuses_produce_failed_verdict(tmp_path: Path) -> None:
    scenarios = (
        (FaultConfig(fault_type=FaultType.TEST_FAILED), sys.executable, StatusEnum.FAILED),
        (FaultConfig(fault_type=FaultType.TIMEOUT, timeout_seconds=0.05), sys.executable, StatusEnum.TIMEOUT),
        (FaultConfig(fault_type=FaultType.NONE), tmp_path / "missing-python.exe", StatusEnum.ERROR),
    )
    for fault, python, expected_status in scenarios:
        state = run_request("check", fault, cat_python=python, repo_root=ROOT)
        assert state["evidence_check"].is_valid
        assert state["test_results"][0].status is expected_status
        assert (state["verdict"], state["regression_passed"], state["retry_count"]) == (
            "FAILED", False, 0
        )


def test_first_bad_json_then_recovery_uses_only_current_round(monkeypatch) -> None:
    calls: list[FaultConfig] = []

    def transient_run(self: CatSubprocessAdapter, test_id: str, fault: FaultConfig) -> ResultModel:
        calls.append(fault)
        transient_fault = FaultType.BAD_JSON if len(calls) == 1 else FaultType.NONE
        return run_cat_test(
            self.cat_python, self.repo_root, test_id, FaultConfig(fault_type=transient_fault)
        )

    monkeypatch.setattr(CatSubprocessAdapter, "run_test", transient_run)
    state = run_request(
        "check", FaultConfig(fault_type=FaultType.BAD_JSON),
        cat_python=sys.executable, repo_root=ROOT,
    )
    first, second = state["test_results"]
    assert len(calls) == 2
    assert all(fault.fault_type is FaultType.BAD_JSON for fault in calls)
    assert first.stdout_summary.strip() == BAD_JSON_MARKER
    assert second.status is StatusEnum.PASSED
    assert state["current_round_results"] == [second]
    assert state["evidence_check"].checked_execution_ids == [second.execution_id]
    assert (state["verdict"], state["regression_passed"], state["retry_count"]) == (
        "PASSED", True, 1
    )
    assert f"{first.execution_id}=PASSED" not in state["final_answer"]
    assert f"{second.execution_id}=PASSED" in state["final_answer"]


def test_bad_json_request_does_not_pollute_next_request() -> None:
    degraded = run_request("bad", FaultConfig(fault_type=FaultType.BAD_JSON), cat_python=sys.executable, repo_root=ROOT)
    normal = run_request("normal", FaultConfig(fault_type=FaultType.NONE), cat_python=sys.executable, repo_root=ROOT)
    assert degraded["verdict"] == "DEGRADED"
    assert (normal["verdict"], normal["regression_passed"]) == ("PASSED", True)
    assert len(normal["test_results"]) == 1
    assert normal["test_results"][0].execution_id not in {
        result.execution_id for result in degraded["test_results"]
    }


def test_api_http_200_exposes_degraded_machine_verdict() -> None:
    with TestClient(build_app(sys.executable, ROOT)) as client:
        response = client.post(
            "/run", json={"user_query": "check", "fault_config": {"fault_type": "BAD_JSON"}}
        )
    assert response.status_code == 200
    body = response.json()
    assert body["verdict"] == "DEGRADED"
    assert body["regression_passed"] is False
    assert body["evidence_check"]["is_valid"] is False
    assert body["retry_count"] == 1
    assert len(body["test_results"]) == 2
    assert body["final_answer"].startswith("DEGRADED:")


def test_multi_test_failure_never_passes() -> None:
    failing_id = "ayakocat.initialization.core_tick"
    state = run_request(
        "check",
        FaultConfig(fault_type=FaultType.TEST_FAILED, target_test_id=failing_id),
        selected_tests=[DEFAULT_TEST_ID, failing_id],
        cat_python=sys.executable,
        repo_root=ROOT,
    )
    assert state["evidence_check"].is_valid
    assert [result.status for result in state["current_round_results"]] == [
        StatusEnum.PASSED, StatusEnum.FAILED
    ]
    assert (state["verdict"], state["regression_passed"]) == ("FAILED", False)


def test_degraded_report_mentions_exactly_observed_uuids() -> None:
    state = run_request(
        "check", FaultConfig(fault_type=FaultType.BAD_JSON),
        cat_python=sys.executable, repo_root=ROOT,
    )
    observed = {result.execution_id for result in state["test_results"]}
    reported = set(UUID_PATTERN.findall(state["final_answer"]))
    assert reported == observed
