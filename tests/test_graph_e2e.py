import sys
from pathlib import Path

from fastapi.testclient import TestClient

from ayakodev.bootstrap import build_app
from ayakodev.cat_adapter import BAD_JSON_MARKER
from ayakodev.contracts import FaultConfig, FaultType, TestStatus as StatusEnum
from ayakodev.graph import DEFAULT_TEST_ID, run_request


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
