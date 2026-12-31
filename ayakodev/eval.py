"""Reproducible selection metrics for the frozen evaluation cases."""

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal, Sequence

from .contracts import FaultType, SelectionMetrics
from .selector import RuleBasedTestSelector, TestSelector
from .test_registry import EvalCase, load_eval_cases, load_test_registry


DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DEFAULT_REGISTRY_PATH = DATA_DIR / "test_registry.json"
DEFAULT_FROZEN_CASES_PATH = DATA_DIR / "eval_cases_frozen.json"
GateVerdict = Literal["PASSED", "FAILED", "DEGRADED"]
GateRunner = Callable[[EvalCase, list[str]], tuple[GateVerdict, bool]]


@dataclass(frozen=True)
class CaseDetail:
    case_id: str
    expected: list[str]
    selected: list[str]
    precision: float
    recall: float
    f1: float
    exact_match: bool
    verdict: GateVerdict | None
    regression_passed: bool | None


@dataclass(frozen=True)
class AggregateMetrics:
    precision: float
    recall: float
    f1: float


@dataclass(frozen=True)
class EvaluationReport:
    cases: list[CaseDetail]
    micro: AggregateMetrics
    macro: AggregateMetrics
    exact_match_rate: float


def _ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def _f1(precision: float, recall: float) -> float:
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def compute_selection_metrics(
    expected_test_ids: Sequence[str], selected_test_ids: Sequence[str]
) -> SelectionMetrics:
    """Score unique test IDs as sets while retaining their original order in the contract."""
    expected = set(expected_test_ids)
    selected = set(selected_test_ids)
    true_positives = len(expected & selected)
    precision = _ratio(true_positives, len(selected))
    recall = _ratio(true_positives, len(expected))
    return SelectionMetrics(
        expected_test_ids=list(expected_test_ids),
        selected_test_ids=list(selected_test_ids),
        precision=precision,
        recall=recall,
        f1=_f1(precision, recall),
    )


def evaluate_cases(
    cases: Sequence[EvalCase],
    selector: TestSelector,
    *,
    gate_runner: GateRunner | None = None,
) -> EvaluationReport:
    """Evaluate selector output; run a graph gate only when a caller supplies one."""
    details: list[CaseDetail] = []
    micro_true_positives = 0
    micro_selected = 0
    micro_expected = 0

    for case in cases:
        selected = selector.select(case.query).test_ids
        metrics = compute_selection_metrics(case.expected_test_ids, selected)
        expected_set = set(case.expected_test_ids)
        selected_set = set(selected)
        micro_true_positives += len(expected_set & selected_set)
        micro_selected += len(selected_set)
        micro_expected += len(expected_set)
        verdict, regression_passed = gate_runner(case, selected) if gate_runner else (None, None)
        details.append(CaseDetail(
            case_id=case.case_id,
            expected=list(case.expected_test_ids),
            selected=list(selected),
            precision=metrics.precision,
            recall=metrics.recall,
            f1=metrics.f1,
            exact_match=expected_set == selected_set,
            verdict=verdict,
            regression_passed=regression_passed,
        ))

    micro_precision = _ratio(micro_true_positives, micro_selected)
    micro_recall = _ratio(micro_true_positives, micro_expected)
    count = len(details)
    return EvaluationReport(
        cases=details,
        micro=AggregateMetrics(
            precision=micro_precision,
            recall=micro_recall,
            f1=_f1(micro_precision, micro_recall),
        ),
        macro=AggregateMetrics(
            precision=sum(detail.precision for detail in details) / count if count else 0.0,
            recall=sum(detail.recall for detail in details) / count if count else 0.0,
            f1=sum(detail.f1 for detail in details) / count if count else 0.0,
        ),
        exact_match_rate=_ratio(sum(detail.exact_match for detail in details), count),
    )


def run_frozen_evaluation(
    registry_path: str | Path = DEFAULT_REGISTRY_PATH,
    cases_path: str | Path = DEFAULT_FROZEN_CASES_PATH,
    *,
    gate_runner: GateRunner | None = None,
) -> EvaluationReport:
    registry = load_test_registry(registry_path)
    cases = load_eval_cases(cases_path, registry)
    return evaluate_cases(cases, RuleBasedTestSelector(registry), gate_runner=gate_runner)


def render_markdown(report: EvaluationReport, cases: Sequence[EvalCase]) -> str:
    fault_cases = [case for case in cases if case.fault_type is not FaultType.NONE]
    lines = [
        "# 冻结集规则选测基线",
        "",
        "输入：`data/test_registry.json`、`data/eval_cases_frozen.json`；选择器：`RuleBasedTestSelector`。",
        "集合指标按去重后的测试 ID 计算；分母为零时记 0.0。Micro 汇总交集与集合大小，Macro 取逐条平均。",
        "本报告只运行选测规则；图门禁未执行时 `verdict` 与 `regression_passed` 为 `null`。",
        f"冻结集故障样例 {len(fault_cases)} 条的期望 ID 均经加载器核验为已启用资产。",
        "",
        "| case_id | expected | selected | precision | recall | f1 | exact_match | verdict | regression_passed |",
        "| --- | --- | --- | ---: | ---: | ---: | --- | --- | --- |",
    ]
    for detail in report.cases:
        expected = ", ".join(detail.expected) or "∅"
        selected = ", ".join(detail.selected) or "∅"
        verdict = detail.verdict if detail.verdict is not None else "null"
        passed = str(detail.regression_passed).lower() if detail.regression_passed is not None else "null"
        lines.append(
            f"| {detail.case_id} | {expected} | {selected} | "
            f"{detail.precision:.3f} | {detail.recall:.3f} | {detail.f1:.3f} | "
            f"{str(detail.exact_match).lower()} | {verdict} | {passed} |"
        )
    lines.extend([
        "",
        "| 汇总 | precision | recall | f1 |",
        "| --- | ---: | ---: | ---: |",
        f"| Micro | {report.micro.precision:.3f} | {report.micro.recall:.3f} | {report.micro.f1:.3f} |",
        f"| Macro | {report.macro.precision:.3f} | {report.macro.recall:.3f} | {report.macro.f1:.3f} |",
        "",
        f"Exact Match 率：{report.exact_match_rate:.3f}（{sum(detail.exact_match for detail in report.cases)}/{len(report.cases)}）。",
        "",
    ])
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the frozen rule-based test selector")
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY_PATH)
    parser.add_argument("--cases", type=Path, default=DEFAULT_FROZEN_CASES_PATH)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    registry = load_test_registry(args.registry)
    cases = load_eval_cases(args.cases, registry)
    report = evaluate_cases(cases, RuleBasedTestSelector(registry))
    markdown = render_markdown(report, cases)
    if args.output is None:
        print(markdown)
    else:
        args.output.write_text(markdown, encoding="utf-8")
        print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
