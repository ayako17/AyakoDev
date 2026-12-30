import pytest

from ayakodev.cat_adapter import BAD_JSON_MARKER
from ayakodev.contracts import TestResult as ResultModel, TestStatus as StatusEnum
from ayakodev.evidence_validator import EvidenceValidator


def result(execution_id: str, *, stdout: str = "", stderr: str = "") -> ResultModel:
    return ResultModel(
        execution_id=execution_id,
        test_id="tests.test_example.ExampleTest.test_ok",
        status=StatusEnum.PASSED,
        duration_ms=1.0,
        exit_code=0,
        stdout_summary=stdout,
        stderr_summary=stderr,
    )


def test_valid_evidence() -> None:
    check = EvidenceValidator.validate(["run-2", "run-1"], [result("run-1"), result("run-2")])

    assert check.is_valid
    assert check.checked_execution_ids == ["run-2", "run-1"]
    assert check.missing_or_mismatched == []
    assert check.reason is None


def test_missing_execution_id() -> None:
    check = EvidenceValidator.validate(["run-1", "missing"], [result("run-1")])

    assert not check.is_valid
    assert check.checked_execution_ids == ["run-1"]
    assert check.missing_or_mismatched == ["missing"]
    assert "missing execution_id" in check.reason


@pytest.mark.parametrize(
    "field,marker", [("stdout", BAD_JSON_MARKER), ("stderr", "MALFORMED_JSON")]
)
def test_bad_json_interception(field: str, marker: str) -> None:
    output = {field: marker}
    check = EvidenceValidator.validate(["run-1"], [result("run-1", **output)])

    assert not check.is_valid
    assert check.missing_or_mismatched == ["run-1"]
    assert "BAD_JSON marker" in check.reason


@pytest.mark.parametrize("claims", [[], ["missing"]])
def test_empty_results(claims: list[str]) -> None:
    check = EvidenceValidator.validate(claims, [])

    assert not check.is_valid
    assert "no test results" in check.reason


def test_duplicate_claim_and_conflicting_results() -> None:
    duplicate_claim = EvidenceValidator.validate(["run-1", "run-1"], [result("run-1")])
    conflicting_results = EvidenceValidator.validate(
        ["run-1"], [result("run-1"), result("run-1", stderr="different")]
    )

    assert not duplicate_claim.is_valid
    assert duplicate_claim.missing_or_mismatched == ["run-1"]
    assert "duplicate claimed" in duplicate_claim.reason
    assert not conflicting_results.is_valid
    assert conflicting_results.missing_or_mismatched == ["run-1"]
    assert "duplicate result" in conflicting_results.reason


def test_unclaimed_result_is_rejected() -> None:
    check = EvidenceValidator.validate(["run-1"], [result("run-1"), result("run-2")])

    assert not check.is_valid
    assert check.missing_or_mismatched == ["run-2"]
