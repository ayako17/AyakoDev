"""Static test asset and evaluation case contracts."""

from pathlib import Path
from typing import ClassVar, Iterable, Self

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

from .contracts import FaultType


class TestEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__: ClassVar[bool] = False

    test_id: str
    title: str
    runner_kind: str
    target: str
    capabilities: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    enabled: bool = True

    @field_validator("test_id")
    @classmethod
    def nonempty_test_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("test_id must not be empty")
        return value.strip()


class EvalCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    query: str
    expected_test_ids: list[str]
    fault_type: FaultType
    notes: str = ""


class TestRegistry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__: ClassVar[bool] = False

    schema_version: str
    entries: list[TestEntry]

    @model_validator(mode="after")
    def validate_unique_ids(self) -> Self:
        seen: set[str] = set()
        for entry in self.entries:
            if entry.test_id in seen:
                raise ValueError(f"duplicate test_id: {entry.test_id}")
            seen.add(entry.test_id)
        return self

    def get(self, test_id: str) -> TestEntry | None:
        return next((entry for entry in self.entries if entry.test_id == test_id), None)

    def require(self, test_id: str) -> TestEntry:
        entry = self.get(test_id)
        if entry is None:
            raise KeyError(test_id)
        return entry

    def filter_allowed(self, test_ids: Iterable[str]) -> list[str]:
        """Return known, enabled IDs once each, in requested order."""
        allowed: list[str] = []
        seen: set[str] = set()
        for test_id in test_ids:
            entry = self.get(test_id)
            if entry is not None and entry.enabled and test_id not in seen:
                allowed.append(test_id)
                seen.add(test_id)
        return allowed


def load_test_registry(path: str | Path) -> TestRegistry:
    return TestRegistry.model_validate_json(Path(path).read_bytes())


def load_eval_cases(path: str | Path, registry: TestRegistry) -> list[EvalCase]:
    cases = TypeAdapter(list[EvalCase]).validate_json(Path(path).read_bytes())
    seen_case_ids: set[str] = set()
    for case in cases:
        if not case.case_id.strip() or case.case_id in seen_case_ids:
            raise ValueError(f"empty or duplicate case_id: {case.case_id!r}")
        seen_case_ids.add(case.case_id)
        for test_id in case.expected_test_ids:
            entry = registry.get(test_id)
            if entry is None or not entry.enabled:
                raise ValueError(f"case {case.case_id!r} references unknown or disabled test_id: {test_id!r}")
    return cases
