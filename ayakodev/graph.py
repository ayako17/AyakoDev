"""Minimal test execution graph with an evidence gate and bounded retries."""

from collections import Counter
import sys
from pathlib import Path
from typing import Literal
from uuid import uuid4

from langgraph.graph import END, START, StateGraph

from .cat_adapter import CatSubprocessAdapter
from .contracts import AgentState, EvidenceCheckResult, FaultConfig, TestResult, TestStatus
from .evidence_validator import EvidenceValidator


DEFAULT_TEST_ID = "tests/fixtures/gesture_stub.py"


def evaluate_regression(
    evidence_check: EvidenceCheckResult | None,
    selected_tests: list[str],
    current_results: list[TestResult],
) -> tuple[Literal["PASSED", "FAILED", "DEGRADED"], bool]:
    """Return the current round's verdict using only validated execution evidence."""
    degraded: tuple[Literal["DEGRADED"], bool] = ("DEGRADED", False)
    if evidence_check is None or not evidence_check.is_valid:
        return degraded
    if not current_results or len(current_results) != len(selected_tests):
        return degraded
    if Counter(result.test_id for result in current_results) != Counter(selected_tests):
        return degraded

    execution_ids = [result.execution_id for result in current_results]
    if any(not execution_id.strip() for execution_id in execution_ids):
        return degraded
    if len(set(execution_ids)) != len(execution_ids):
        return degraded
    if Counter(evidence_check.checked_execution_ids) != Counter(execution_ids):
        return degraded
    if evidence_check.missing_or_mismatched:
        return degraded

    statuses = [result.status for result in current_results]
    if any(not isinstance(status, TestStatus) for status in statuses):
        return degraded
    if all(status is TestStatus.PASSED for status in statuses):
        return "PASSED", True
    return "FAILED", False


def build_graph(
    cat_python: str | Path,
    repo_root: str | Path,
    *,
    max_retries: int = 1,
):
    """Compile a graph whose retry budget and adapter belong to this invocation."""
    if isinstance(max_retries, bool) or not isinstance(max_retries, int) or max_retries < 0:
        raise ValueError("max_retries must be a non-negative integer")

    adapter = CatSubprocessAdapter(cat_python, repo_root)

    def select_tests(state: AgentState) -> dict:
        return {"selected_tests": state["selected_tests"] or [DEFAULT_TEST_ID]}

    def execute_tests(state: AgentState) -> dict:
        results = [
            adapter.run_test(test_id, state["fault_config"])
            for test_id in state["selected_tests"]
        ]
        return {"test_results": results, "current_round_results": results}

    def validate_evidence(state: AgentState) -> dict:
        current_results = state["current_round_results"]
        claimed_ids = [result.execution_id for result in current_results]
        evidence = EvidenceValidator.validate(claimed_ids, current_results)
        verdict, regression_passed = evaluate_regression(
            evidence, state["selected_tests"], current_results
        )
        return {
            "evidence_check": evidence,
            "verdict": verdict,
            "regression_passed": regression_passed,
        }

    def retry_or_fallback(state: AgentState) -> dict:
        return {"retry_count": state["retry_count"] + 1}

    def synthesize_report(state: AgentState) -> dict:
        evidence = state["evidence_check"]
        results: list[TestResult] = state["test_results"]
        current_results = state["current_round_results"]
        verdict, regression_passed = evaluate_regression(
            evidence, state["selected_tests"], current_results
        )
        execution_ids = ", ".join(result.execution_id for result in results) or "none"
        if verdict == "PASSED":
            outcomes = ", ".join(
                f"{result.execution_id}={result.status.value}"
                for result in current_results
            )
            report = (
                f"PASSED: evidence valid. Observed execution IDs: {execution_ids}. "
                f"Verified outcomes: {outcomes}."
            )
        elif verdict == "FAILED":
            outcomes = ", ".join(
                f"{result.execution_id}={result.status.value}"
                for result in current_results
            )
            report = (
                f"FAILED: regression tests reported failure. "
                f"Observed execution IDs: {execution_ids}. Verified outcomes: {outcomes}."
            )
        else:
            report = f"DEGRADED: regression evidence rejected. Observed execution IDs: {execution_ids}."
        return {
            "regression_passed": regression_passed,
            "verdict": verdict,
            "final_answer": report,
        }

    def route_after_validation(state: AgentState) -> str:
        if state["verdict"] != "DEGRADED":
            return "synthesize_report"
        if state["retry_count"] < max_retries:
            return "retry_or_fallback"
        return "synthesize_report"

    builder = StateGraph(AgentState)
    builder.add_node("select_tests", select_tests)
    builder.add_node("execute_tests", execute_tests)
    builder.add_node("validate_evidence", validate_evidence)
    builder.add_node("retry_or_fallback", retry_or_fallback)
    builder.add_node("synthesize_report", synthesize_report)
    builder.add_edge(START, "select_tests")
    builder.add_edge("select_tests", "execute_tests")
    builder.add_edge("execute_tests", "validate_evidence")
    builder.add_conditional_edges("validate_evidence", route_after_validation)
    builder.add_edge("retry_or_fallback", "execute_tests")
    builder.add_edge("synthesize_report", END)
    return builder.compile()


def run_request(
    user_query: str,
    fault_config: FaultConfig,
    *,
    selected_tests: list[str] | None = None,
    request_id: str | None = None,
    cat_python: str | Path | None = None,
    repo_root: str | Path | None = None,
    max_retries: int = 1,
) -> AgentState:
    """Run one request with an explicit fault config and return its full state."""
    root = Path(repo_root) if repo_root is not None else Path(__file__).resolve().parents[1]
    python = cat_python if cat_python is not None else sys.executable
    graph = build_graph(python, root, max_retries=max_retries)
    initial: AgentState = {
        "request_id": request_id or str(uuid4()),
        "user_query": user_query,
        "fault_config": fault_config,
        "selected_tests": list(selected_tests) if selected_tests is not None else [],
        "test_results": [],
        "current_round_results": [],
        "evidence_check": None,
        "regression_passed": False,
        "verdict": "DEGRADED",
        "final_answer": "",
        "retry_count": 0,
    }
    return graph.invoke(initial, config={"recursion_limit": 6 + 4 * max_retries})
