"""Fault injection, test evidence, and agent state contracts."""

import operator
from enum import Enum
from typing import Annotated, Literal, Self, TypedDict

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FaultType(str, Enum):
    NONE = "NONE"
    TIMEOUT = "TIMEOUT"
    TEST_FAILED = "TEST_FAILED"
    BAD_JSON = "BAD_JSON"


class FaultConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fault_type: FaultType
    target_test_id: str | None = None
    timeout_seconds: float | None = Field(default=None, gt=0)
    reason: str | None = None

    @model_validator(mode="after")
    def require_timeout_for_timeout_fault(self) -> Self:
        if self.fault_type is FaultType.TIMEOUT and self.timeout_seconds is None:
            raise ValueError("TIMEOUT requires timeout_seconds")
        return self


class TestStatus(str, Enum):
    PASSED = "PASSED"
    FAILED = "FAILED"
    ERROR = "ERROR"
    TIMEOUT = "TIMEOUT"


class TestResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    execution_id: str
    test_id: str
    status: TestStatus
    duration_ms: float = Field(ge=0)
    exit_code: int | None = None
    stdout_summary: str = ""
    stderr_summary: str = ""
    raw_artifact_path: str | None = None


class EvidenceCheckResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_valid: bool
    checked_execution_ids: list[str] = Field(default_factory=list)
    missing_or_mismatched: list[str] = Field(default_factory=list)
    reason: str | None = None


class SelectionMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_test_ids: list[str]
    selected_test_ids: list[str]
    precision: float = Field(ge=0.0, le=1.0)
    recall: float = Field(ge=0.0, le=1.0)
    f1: float = Field(ge=0.0, le=1.0)


class AgentState(TypedDict):
    request_id: str
    user_query: str
    fault_config: FaultConfig
    selected_tests: list[str]
    test_results: Annotated[list[TestResult], operator.add]
    current_round_results: list[TestResult]
    evidence_check: EvidenceCheckResult | None
    regression_passed: bool
    verdict: Literal["PASSED", "FAILED", "DEGRADED"]
    final_answer: str
    retry_count: int
