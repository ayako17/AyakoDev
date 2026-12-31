from pathlib import Path

from ayakodev.selector import RuleBasedTestSelector
from ayakodev.test_registry import (
    TestEntry as RegistryEntry,
    TestRegistry as RegistryModel,
    load_eval_cases,
    load_test_registry,
)


ROOT = Path(__file__).resolve().parents[1]


def _entry(test_id: str, capabilities: list[str], *, enabled: bool = True) -> RegistryEntry:
    return RegistryEntry(
        test_id=test_id,
        title=test_id,
        runner_kind="script",
        target="tests/fixtures/gesture_stub.py",
        capabilities=capabilities,
        enabled=enabled,
    )


def test_single_capability_hit_uses_registered_metadata() -> None:
    registry = load_test_registry(ROOT / "data" / "test_registry.json")
    selection = RuleBasedTestSelector(registry).select("验证手势识别")
    assert selection.test_ids == ["stub.gesture_json"]
    assert "gesture" in selection.explanation


def test_multiple_capabilities_require_intersection() -> None:
    registry = RegistryModel(
        schema_version="1.0",
        entries=[
            _entry("vision-and-tracking", ["vision", "tracking"]),
            _entry("vision-only", ["vision"]),
            _entry("tracking-only", ["tracking"]),
        ],
    )
    selection = RuleBasedTestSelector(registry).select("verify vision tracking")
    assert selection.test_ids == ["vision-and-tracking"]
    assert "tracking" in selection.explanation
    assert "vision" in selection.explanation


def test_unmatched_query_returns_explicit_empty_set() -> None:
    registry = load_test_registry(ROOT / "data" / "test_registry.json")
    selection = RuleBasedTestSelector(registry).select("quantum banana orbit")
    assert selection.test_ids == []
    assert "no enabled registry asset" in selection.explanation


def test_disabled_assets_are_excluded() -> None:
    registry = RegistryModel(
        schema_version="1.0",
        entries=[
            _entry("vision-and-tracking", ["vision", "tracking"], enabled=False),
            _entry("vision-only", ["vision"]),
        ],
    )
    selection = RuleBasedTestSelector(registry).select("vision tracking")
    assert selection.test_ids == []
    assert "no enabled registry asset" in selection.explanation


def test_development_queries_select_expected_assets() -> None:
    registry = load_test_registry(ROOT / "data" / "test_registry.json")
    selector = RuleBasedTestSelector(registry)
    cases = load_eval_cases(ROOT / "data" / "eval_cases_dev.json", registry)
    assert [(case.case_id, selector.select(case.query).test_ids) for case in cases] == [
        (case.case_id, case.expected_test_ids) for case in cases
    ]
