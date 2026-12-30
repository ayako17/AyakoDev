"""Deterministically match claimed executions to recorded test results."""

from collections import Counter

from .cat_adapter import BAD_JSON_MARKER
from .contracts import EvidenceCheckResult, TestResult


_BAD_JSON_MARKERS = (
    BAD_JSON_MARKER.lower(),
    "bad_json",
    "malformed_json",
    "malformed json",
)


def _has_bad_json_marker(result: TestResult) -> bool:
    output = f"{result.stdout_summary}\n{result.stderr_summary}".lower()
    return any(marker in output for marker in _BAD_JSON_MARKERS)


class EvidenceValidator:
    @staticmethod
    def validate(
        claimed_execution_ids: list[str], results: list[TestResult]
    ) -> EvidenceCheckResult:
        claim_counts = Counter(claimed_execution_ids)
        result_counts = Counter(result.execution_id for result in results)
        claimed_ids = list(dict.fromkeys(claimed_execution_ids))
        result_ids = list(dict.fromkeys(result.execution_id for result in results))

        checked: list[str] = []
        mismatched: list[str] = []
        reasons: list[str] = []

        def reject(execution_id: str, reason: str) -> None:
            if execution_id not in mismatched:
                mismatched.append(execution_id)
            reasons.append(reason)

        if not results:
            reasons.append("no test results")

        for execution_id in claimed_ids:
            if not execution_id.strip():
                reject(execution_id, "blank claimed execution_id")
            if claim_counts[execution_id] > 1:
                reject(execution_id, f"duplicate claimed execution_id: {execution_id}")
            if result_counts[execution_id] == 0:
                reject(execution_id, f"missing execution_id: {execution_id}")
            elif result_counts[execution_id] == 1:
                checked.append(execution_id)

        for execution_id in result_ids:
            if not execution_id.strip():
                reject(execution_id, "blank result execution_id")
            if result_counts[execution_id] > 1:
                reject(execution_id, f"duplicate result execution_id: {execution_id}")
            if execution_id not in claim_counts:
                reject(execution_id, f"unclaimed execution_id: {execution_id}")

        for result in results:
            if _has_bad_json_marker(result):
                reject(result.execution_id, f"BAD_JSON marker: {result.execution_id}")

        return EvidenceCheckResult(
            is_valid=not reasons,
            checked_execution_ids=checked,
            missing_or_mismatched=mismatched,
            reason="; ".join(reasons) if reasons else None,
        )
