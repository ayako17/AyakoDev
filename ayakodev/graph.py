"""Minimal test execution graph with an evidence gate and bounded retries."""

from collections import Counter
import math
import sys
from pathlib import Path
from typing import Literal
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from .cat_adapter import CatSubprocessAdapter
from .contracts import AgentState, EvidenceCheckResult, FaultConfig, FaultType, TestResult, TestStatus
from .evidence_validator import EvidenceValidator
from .selector import RuleBasedTestSelector, TestSelector
from .test_registry import TestRegistry, load_test_registry


DEFAULT_TEST_ID = "stub.gesture_json"
DEFAULT_REGISTRY_PATH = Path(__file__).resolve().parents[1] / "data" / "test_registry.json"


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
    registry: TestRegistry | None = None,
    selector: TestSelector | None = None,
):
    """Compile a graph whose retry budget and adapter belong to this invocation."""
    if isinstance(max_retries, bool) or not isinstance(max_retries, int) or max_retries < 0:
        raise ValueError("max_retries must be a non-negative integer")

    active_registry = registry if registry is not None else load_test_registry(DEFAULT_REGISTRY_PATH)
    active_selector = selector if selector is not None else RuleBasedTestSelector(active_registry)
    adapter = CatSubprocessAdapter(cat_python, repo_root)

    def rejected(test_ids: list[str], reason: str) -> dict:
        return {
            "test_results": [],
            "current_round_results": [],
            "evidence_check": EvidenceCheckResult(
                is_valid=False,
                missing_or_mismatched=test_ids,
                reason=reason,
            ),
        }

    def select_tests(state: AgentState) -> dict:
        if state["selected_tests"]:
            candidates = state["selected_tests"]
            explanation = "explicit test IDs"
        else:
            selection = active_selector.select(state["user_query"])
            candidates, explanation = selection
        if not candidates:
            return {
                "selected_tests": [],
                "evidence_check": EvidenceCheckResult(
                    is_valid=False,
                    reason=f"test selection returned no matches: {explanation}",
                ),
            }
        allowed = active_registry.filter_allowed(candidates)
        denied = list(dict.fromkeys(test_id for test_id in candidates if test_id not in allowed))
        if denied:
            return {
                "selected_tests": allowed,
                "evidence_check": EvidenceCheckResult(
                    is_valid=False,
                    missing_or_mismatched=denied,
                    reason="test selection rejected by registry",
                ),
            }
        return {"selected_tests": allowed, "evidence_check": None}

    def execute_tests(state: AgentState) -> dict:
        entries = [active_registry.get(test_id) for test_id in state["selected_tests"]]
        denied = [
            test_id
            for test_id, entry in zip(state["selected_tests"], entries)
            if entry is None or not entry.enabled
        ]
        if denied:
            return rejected(denied, "test execution rejected by registry")

        try:
            fault = FaultConfig.model_validate(state["fault_config"].model_dump(mode="python"))
        except (AttributeError, ValidationError):
            return rejected([], "invalid FaultConfig")
        if fault.fault_type is FaultType.TIMEOUT and (
            fault.timeout_seconds is None or not math.isfinite(fault.timeout_seconds)
        ):
            return rejected([], "invalid FaultConfig")
        if fault.target_test_id is not None:
            target_entry = active_registry.get(fault.target_test_id)
            if target_entry is None or not target_entry.enabled:
                return rejected([fault.target_test_id], "fault target rejected by registry")

        results: list[TestResult] = []
        for entry in entries:
            if entry is None:
                return rejected([], "test execution rejected by registry")
            call_fault = fault
            if fault.target_test_id == entry.test_id:
                call_fault = FaultConfig.model_validate({
                    **fault.model_dump(mode="python"), "target_test_id": entry.target,
                })
            result = adapter.run_test(entry.target, call_fault)
            results.append(TestResult.model_validate({
                **result.model_dump(mode="python"), "test_id": entry.test_id,
            }))
        return {
            "test_results": results,
            "current_round_results": results,
            "evidence_check": None,
        }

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

    def route_after_selection(state: AgentState) -> str:
        return "synthesize_report" if state["evidence_check"] is not None else "execute_tests"

    def route_after_execution(state: AgentState) -> str:
        return "synthesize_report" if state["evidence_check"] is not None else "validate_evidence"

    builder = StateGraph(AgentState)
    builder.add_node("select_tests", select_tests)
    builder.add_node("execute_tests", execute_tests)
    builder.add_node("validate_evidence", validate_evidence)
    builder.add_node("retry_or_fallback", retry_or_fallback)
    builder.add_node("synthesize_report", synthesize_report)
    builder.add_edge(START, "select_tests")
    builder.add_conditional_edges("select_tests", route_after_selection)
    builder.add_conditional_edges("execute_tests", route_after_execution)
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
    registry: TestRegistry | None = None,
    selector: TestSelector | None = None,
) -> AgentState:
    """Run one request with an explicit fault config and return its full state."""
    root = Path(repo_root) if repo_root is not None else Path(__file__).resolve().parents[1]
    python = cat_python if cat_python is not None else sys.executable
    graph = build_graph(
        python, root, max_retries=max_retries, registry=registry, selector=selector
    )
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
