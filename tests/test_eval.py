from pathlib import Path

import pytest

from ayakodev.contracts import FaultType
from ayakodev.eval import (
    compute_selection_metrics,
    evaluate_cases,
    render_markdown,
    run_frozen_evaluation,
)
from ayakodev.selector import SelectionResult
from ayakodev.test_registry import EvalCase, load_eval_cases, load_test_registry


ROOT = Path(__file__).resolve().parents[1]


class MappingSelector:
    def __init__(self, selections: dict[str, list[str]]) -> None:
        self.selections = selections

    def select(self, query: str) -> SelectionResult:
        return SelectionResult(self.selections[query], "fixed selection")


def _case(case_id: str, expected: list[str]) -> EvalCase:
    return EvalCase(
        case_id=case_id, query=case_id, expected_test_ids=expected,
        fault_type=FaultType.NONE,
    )


def test_perfect_set_match() -> None:
    metrics = compute_selection_metrics(["a", "b"], ["b", "a"])
    assert (metrics.precision, metrics.recall, metrics.f1) == (1.0, 1.0, 1.0)
    report = evaluate_cases([_case("perfect", ["a", "b"])], MappingSelector({"perfect": ["b", "a"]}))
    assert report.cases[0].exact_match
    assert report.exact_match_rate == 1.0


def test_partial_match_and_micro_macro_summary() -> None:
    cases = [_case("partial", ["a", "b"]), _case("perfect", ["c"])]
    selector = MappingSelector({"partial": ["a", "x"], "perfect": ["c"]})
    report = evaluate_cases(cases, selector)

    assert (report.cases[0].precision, report.cases[0].recall, report.cases[0].f1) == (
        0.5, 0.5, 0.5,
    )
    assert (report.micro.precision, report.micro.recall, report.micro.f1) == pytest.approx(
        (2 / 3, 2 / 3, 2 / 3)
    )
    assert (report.macro.precision, report.macro.recall, report.macro.f1) == (
        0.75, 0.75, 0.75,
    )
    assert report.exact_match_rate == 0.5


def test_missing_selection_scores_zero() -> None:
    metrics = compute_selection_metrics(["a"], [])
    assert (metrics.precision, metrics.recall, metrics.f1) == (0.0, 0.0, 0.0)
    report = evaluate_cases([_case("missing", ["a"])], MappingSelector({"missing": []}))
    assert not report.cases[0].exact_match
    assert report.cases[0].selected == []


def test_zero_division_edges_and_empty_dataset() -> None:
    assert (compute_selection_metrics([], []).precision,
            compute_selection_metrics([], []).recall,
            compute_selection_metrics([], []).f1) == (0.0, 0.0, 0.0)
    assert compute_selection_metrics([], ["a"]).recall == 0.0
    report = evaluate_cases([], MappingSelector({}))
    assert (report.micro.precision, report.micro.recall, report.micro.f1) == (0.0, 0.0, 0.0)
    assert (report.macro.precision, report.macro.recall, report.macro.f1) == (0.0, 0.0, 0.0)
    assert report.exact_match_rate == 0.0


def test_gate_runner_is_optional_and_populates_verdict_when_supplied() -> None:
    case = _case("single", ["a"])
    selector = MappingSelector({"single": ["a"]})
    selection_only = evaluate_cases([case], selector)
    with_gate = evaluate_cases(
        [case], selector, gate_runner=lambda _case, _selected: ("PASSED", True)
    )
    assert (selection_only.cases[0].verdict, selection_only.cases[0].regression_passed) == (
        None, None,
    )
    assert (with_gate.cases[0].verdict, with_gate.cases[0].regression_passed) == (
        "PASSED", True,
    )


def test_frozen_dataset_runs_and_fault_references_are_enabled() -> None:
    registry_path = ROOT / "data" / "test_registry.json"
    cases_path = ROOT / "data" / "eval_cases_frozen.json"
    registry = load_test_registry(registry_path)
    cases = load_eval_cases(cases_path, registry)
    report = run_frozen_evaluation(registry_path, cases_path)

    assert len(report.cases) == len(cases) == 8
    fault_cases = [case for case in cases if case.fault_type is not FaultType.NONE]
    assert {case.fault_type for case in fault_cases} == {
        FaultType.TIMEOUT, FaultType.TEST_FAILED, FaultType.BAD_JSON,
    }
    assert all(
        registry.require(test_id).enabled
        for case in fault_cases for test_id in case.expected_test_ids
    )
    assert all(detail.verdict is None and detail.regression_passed is None for detail in report.cases)
    assert "frozen-05-timeout" in render_markdown(report, cases)
