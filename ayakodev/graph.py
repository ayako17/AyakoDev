"""Minimal test execution graph with an evidence gate and bounded retries."""

import sys
from pathlib import Path
from uuid import uuid4

from langgraph.graph import END, START, StateGraph

from .cat_adapter import CatSubprocessAdapter
from .contracts import AgentState, FaultConfig, TestResult
from .evidence_validator import EvidenceValidator


DEFAULT_TEST_ID = "tests/fixtures/gesture_stub.py"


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
        return {"test_results": results}

    def validate_evidence(state: AgentState) -> dict:
        current_results = state["test_results"][-len(state["selected_tests"]):]
        claimed_ids = [result.execution_id for result in current_results]
        return {"evidence_check": EvidenceValidator.validate(claimed_ids, current_results)}

    def retry_or_fallback(state: AgentState) -> dict:
        return {"retry_count": state["retry_count"] + 1}

    def synthesize_report(state: AgentState) -> dict:
        evidence = state["evidence_check"]
        results: list[TestResult] = state["test_results"]
        execution_ids = ", ".join(result.execution_id for result in results) or "none"
        if evidence is not None and evidence.is_valid:
            verified_ids = set(evidence.checked_execution_ids)
            outcomes = ", ".join(
                f"{result.execution_id}={result.status.value}"
                for result in results
                if result.execution_id in verified_ids
            )
            report = (
                f"Evidence valid. Observed execution IDs: {execution_ids}. "
                f"Verified outcomes: {outcomes}."
            )
        else:
            reason = evidence.reason if evidence is not None else "evidence check missing"
            report = f"DEGRADED: evidence rejected ({reason}). Observed execution IDs: {execution_ids}."
        return {"final_answer": report}

    def route_after_validation(state: AgentState) -> str:
        evidence = state["evidence_check"]
        if evidence is not None and evidence.is_valid:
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
        "evidence_check": None,
        "final_answer": "",
        "retry_count": 0,
    }
    return graph.invoke(initial, config={"recursion_limit": 6 + 4 * max_retries})
