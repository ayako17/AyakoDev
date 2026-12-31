import sys
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from pydantic import ValidationError

from ayakodev.bootstrap import build_app
from ayakodev.cat_adapter import BAD_JSON_MARKER
from ayakodev.contracts import FaultConfig, FaultType, TestStatus as StatusEnum
from ayakodev.graph import DEFAULT_TEST_ID, run_request
from ayakodev.selector import SelectionResult
from ayakodev.test_registry import (
    TestEntry as RegistryEntry,
    TestRegistry as RegistryModel,
    load_eval_cases,
    load_test_registry,
)


ROOT = Path(__file__).resolve().parents[1]


def test_happy_path_returns_valid_evidence_and_execution_id() -> None:
    state = run_request(
        "Run the gesture stub",
        FaultConfig(fault_type=FaultType.NONE),
        selected_tests=[DEFAULT_TEST_ID],
        cat_python=sys.executable,
        repo_root=ROOT,
    )

    assert state["evidence_check"].is_valid
    assert state["verdict"] == "PASSED"
    assert state["regression_passed"] is True
    assert state["retry_count"] == 0
    assert len(state["test_results"]) == 1
    result = state["test_results"][0]
    assert result.status is StatusEnum.PASSED
    assert result.test_id == DEFAULT_TEST_ID
    assert state["evidence_check"].checked_execution_ids == [result.execution_id]
    assert result.execution_id in state["final_answer"]
    assert "PASSED" in state["final_answer"]

    with TestClient(build_app(sys.executable, ROOT)) as client:
        response = client.post(
            "/run",
            json={"user_query": "Run the gesture stub", "fault_config": {"fault_type": "NONE"}},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["evidence_check"]["is_valid"]
    assert body["verdict"] == "PASSED"
    assert body["regression_passed"] is True
    assert {"evidence_check", "test_results", "retry_count", "final_answer"} <= body.keys()
    assert body["test_results"][0]["execution_id"] in body["final_answer"]


def test_bad_json_retries_then_reports_degraded_evidence() -> None:
    state = run_request(
        "Run the gesture stub",
        FaultConfig(fault_type=FaultType.BAD_JSON, target_test_id=DEFAULT_TEST_ID),
        selected_tests=[DEFAULT_TEST_ID],
        cat_python=sys.executable,
        repo_root=ROOT,
        max_retries=1,
    )

    assert state["retry_count"] == 1
    assert len(state["test_results"]) == 2
    assert len({result.execution_id for result in state["test_results"]}) == 2
    assert not state["evidence_check"].is_valid
    assert state["verdict"] == "DEGRADED"
    assert state["regression_passed"] is False
    assert "BAD_JSON marker" in state["evidence_check"].reason
    assert all(result.stdout_summary.strip() == BAD_JSON_MARKER for result in state["test_results"])
    assert state["final_answer"].startswith("DEGRADED: regression evidence rejected")
    assert all(result.execution_id in state["final_answer"] for result in state["test_results"])
    assert "Verified outcomes:" not in state["final_answer"]


def test_unregistered_id_is_rejected_with_api_audit() -> None:
    selected = ["unregistered.test"]
    with TestClient(build_app(sys.executable, ROOT)) as client:
        response = client.post(
            "/run",
            json={
                "user_query": "run an unknown test",
                "fault_config": {"fault_type": "NONE"},
                "selected_tests": selected,
            },
        )
    assert response.status_code == 200
    body = response.json()
    assert body["selected_tests"] == []
    assert body["test_results"] == []
    assert body["evidence_check"]["missing_or_mismatched"] == selected
    assert body["evidence_check"]["reason"] == "test selection rejected by registry"
    assert (body["verdict"], body["regression_passed"], body["retry_count"]) == (
        "DEGRADED", False, 0,
    )


def test_disabled_id_is_rejected_with_injected_registry() -> None:
    registry = RegistryModel(
        schema_version="1.0",
        entries=[RegistryEntry(
            test_id=DEFAULT_TEST_ID,
            title="disabled stub",
            runner_kind="script",
            target="tests/fixtures/gesture_stub.py",
            enabled=False,
        )],
    )
    state = run_request(
        "run disabled test",
        FaultConfig(fault_type=FaultType.NONE),
        selected_tests=[DEFAULT_TEST_ID],
        cat_python=sys.executable,
        repo_root=ROOT,
        registry=registry,
    )
    assert state["test_results"] == []
    assert state["evidence_check"].missing_or_mismatched == [DEFAULT_TEST_ID]
    assert (state["verdict"], state["regression_passed"]) == ("DEGRADED", False)

    with TestClient(build_app(sys.executable, ROOT, registry=registry)) as client:
        response = client.post(
            "/run",
            json={
                "user_query": "run disabled test",
                "fault_config": {"fault_type": "NONE"},
                "selected_tests": [DEFAULT_TEST_ID],
            },
        )
    assert response.status_code == 200
    assert response.json()["evidence_check"]["missing_or_mismatched"] == [DEFAULT_TEST_ID]
    assert response.json()["regression_passed"] is False


def test_execution_rechecks_registry_after_selection(monkeypatch) -> None:
    registry = RegistryModel(schema_version="1.0", entries=[])
    monkeypatch.setattr(RegistryModel, "filter_allowed", lambda self, test_ids: list(test_ids))
    state = run_request(
        "check execution guard",
        FaultConfig(fault_type=FaultType.NONE),
        selected_tests=["unregistered.test"],
        cat_python=sys.executable,
        repo_root=ROOT,
        registry=registry,
    )
    assert state["test_results"] == []
    assert state["evidence_check"].reason == "test execution rejected by registry"
    assert state["evidence_check"].missing_or_mismatched == ["unregistered.test"]
    assert (state["verdict"], state["regression_passed"]) == ("DEGRADED", False)


def test_unregistered_fault_target_is_rejected() -> None:
    state = run_request(
        "check fault target",
        FaultConfig(fault_type=FaultType.TEST_FAILED, target_test_id="unregistered.test"),
        selected_tests=[DEFAULT_TEST_ID],
        cat_python=sys.executable,
        repo_root=ROOT,
    )
    assert state["test_results"] == []
    assert state["evidence_check"].reason == "fault target rejected by registry"
    assert state["evidence_check"].missing_or_mismatched == ["unregistered.test"]
    assert (state["verdict"], state["regression_passed"]) == ("DEGRADED", False)


@pytest.mark.parametrize("timeout_seconds", [None, float("inf")])
def test_execution_revalidates_timeout_contract(timeout_seconds: float | None) -> None:
    invalid_fault = FaultConfig.model_construct(
        fault_type=FaultType.TIMEOUT, target_test_id=DEFAULT_TEST_ID,
        timeout_seconds=timeout_seconds,
    )
    state = run_request(
        "check invalid timeout",
        invalid_fault,
        selected_tests=[DEFAULT_TEST_ID],
        cat_python=sys.executable,
        repo_root=ROOT,
    )
    assert state["test_results"] == []
    assert state["evidence_check"].reason == "invalid FaultConfig"
    assert (state["verdict"], state["regression_passed"]) == ("DEGRADED", False)


def test_frozen_timeout_case_runs_with_explicit_timeout() -> None:
    registry = load_test_registry(ROOT / "data" / "test_registry.json")
    cases = load_eval_cases(ROOT / "data" / "eval_cases_frozen.json", registry)
    case = next(case for case in cases if case.case_id == "frozen-05-timeout")
    with pytest.raises(ValidationError):
        FaultConfig(fault_type=case.fault_type)

    fault = FaultConfig(
        fault_type=case.fault_type,
        target_test_id=case.expected_test_ids[0],
        timeout_seconds=0.05,
    )
    state = run_request(
        case.query, fault,
        selected_tests=case.expected_test_ids,
        cat_python=sys.executable,
        repo_root=ROOT,
        registry=registry,
    )
    assert state["test_results"][0].status is StatusEnum.TIMEOUT
    assert state["test_results"][0].test_id == case.expected_test_ids[0]
    assert state["evidence_check"].is_valid
    assert (state["verdict"], state["regression_passed"], state["retry_count"]) == (
        "FAILED", False, 0,
    )

    with TestClient(build_app(sys.executable, ROOT, registry=registry)) as client:
        response = client.post(
            "/run",
            json={
                "user_query": case.query,
                "selected_tests": case.expected_test_ids,
                "fault_config": fault.model_dump(mode="json"),
            },
        )
    assert response.status_code == 200
    assert response.json()["test_results"][0]["status"] == "TIMEOUT"
    assert (response.json()["verdict"], response.json()["regression_passed"]) == (
        "FAILED", False,
    )


def test_natural_language_query_selects_registered_stub() -> None:
    state = run_request(
        "验证固定手势 JSON 桩输出。",
        FaultConfig(fault_type=FaultType.NONE),
        cat_python=sys.executable,
        repo_root=ROOT,
    )
    assert state["selected_tests"] == [DEFAULT_TEST_ID]
    assert (state["verdict"], state["regression_passed"]) == ("PASSED", True)


def test_unmatched_query_degrades_without_execution() -> None:
    query = "quantum banana orbit"
    state = run_request(
        query, FaultConfig(fault_type=FaultType.NONE),
        selected_tests=[], cat_python=sys.executable, repo_root=ROOT,
    )
    assert state["selected_tests"] == []
    assert state["test_results"] == []
    assert state["evidence_check"].reason.startswith("test selection returned no matches")
    assert (state["verdict"], state["regression_passed"], state["retry_count"]) == (
        "DEGRADED", False, 0,
    )

    with TestClient(build_app(sys.executable, ROOT)) as client:
        response = client.post(
            "/run", json={"user_query": query, "fault_config": {"fault_type": "NONE"}}
        )
    assert response.status_code == 200
    assert response.json()["selected_tests"] == []
    assert response.json()["regression_passed"] is False


def test_injected_selector_is_whitelisted_and_explicit_ids_bypass_it() -> None:
    class InjectedSelector:
        def __init__(self, test_ids: list[str]) -> None:
            self.test_ids = test_ids
            self.queries: list[str] = []

        def select(self, query: str) -> SelectionResult:
            self.queries.append(query)
            return SelectionResult(self.test_ids, "injected selection")

    selector = InjectedSelector([DEFAULT_TEST_ID])
    state = run_request(
        "arbitrary request", FaultConfig(fault_type=FaultType.NONE),
        selected_tests=[], cat_python=sys.executable, repo_root=ROOT, selector=selector,
    )
    assert selector.queries == ["arbitrary request"]
    assert (state["verdict"], state["regression_passed"]) == ("PASSED", True)

    selected_explicitly = run_request(
        "arbitrary request", FaultConfig(fault_type=FaultType.NONE),
        selected_tests=[DEFAULT_TEST_ID], cat_python=sys.executable, repo_root=ROOT,
        selector=selector,
    )
    assert selector.queries == ["arbitrary request"]
    assert selected_explicitly["selected_tests"] == [DEFAULT_TEST_ID]
    assert selected_explicitly["regression_passed"] is True

    unregistered = InjectedSelector(["unregistered.test"])
    rejected = run_request(
        "arbitrary request", FaultConfig(fault_type=FaultType.NONE),
        selected_tests=[], cat_python=sys.executable, repo_root=ROOT, selector=unregistered,
    )
    assert rejected["test_results"] == []
    assert rejected["evidence_check"].missing_or_mismatched == ["unregistered.test"]
    assert (rejected["verdict"], rejected["regression_passed"]) == ("DEGRADED", False)
