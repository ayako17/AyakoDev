import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from ayakodev.contracts import FaultType
from ayakodev.test_registry import (
    EvalCase,
    TestEntry as RegistryEntry,
    TestRegistry as RegistryModel,
    load_eval_cases,
    load_test_registry,
)


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def _entry(test_id: str, *, enabled: bool = True) -> RegistryEntry:
    return RegistryEntry(
        test_id=test_id,
        title=test_id,
        runner_kind="script",
        target="tests/fixtures/gesture_stub.py",
        enabled=enabled,
    )


def test_static_registry_and_eval_cases_load() -> None:
    registry = load_test_registry(DATA / "test_registry.json")
    dev_cases = load_eval_cases(DATA / "eval_cases_dev.json", registry)
    frozen_cases = load_eval_cases(DATA / "eval_cases_frozen.json", registry)

    assert registry.schema_version == "1.0"
    assert len(registry.entries) >= 3
    assert len(dev_cases) == 4
    assert len(frozen_cases) == 8
    assert registry.require("stub.gesture_json").target == "tests/fixtures/gesture_stub.py"
    assert registry.require("ayakocat.smoke.initialization").runner_kind == "unittest"
    assert frozen_cases[4].fault_type is FaultType.TIMEOUT
    assert all(case.expected_test_ids for case in (*dev_cases, *frozen_cases))


def test_duplicate_and_blank_test_ids_are_rejected(tmp_path: Path) -> None:
    duplicate = {"schema_version": "1.0", "entries": [_entry("same").model_dump(), _entry("same").model_dump()]}
    path = tmp_path / "duplicate.json"
    path.write_text(json.dumps(duplicate), encoding="utf-8")
    with pytest.raises(ValidationError, match="duplicate test_id"):
        load_test_registry(path)
    with pytest.raises(ValidationError, match="test_id must not be empty"):
        _entry("   ")


def test_unknown_test_id_is_rejected_by_require() -> None:
    registry = RegistryModel(schema_version="1.0", entries=[_entry("known")])
    assert registry.get("missing") is None
    with pytest.raises(KeyError, match="missing"):
        registry.require("missing")


@pytest.mark.parametrize("referenced_id", ["missing", "disabled"])
def test_eval_case_references_must_exist_and_be_enabled(tmp_path: Path, referenced_id: str) -> None:
    registry = RegistryModel(
        schema_version="1.0", entries=[_entry("known"), _entry("disabled", enabled=False)]
    )
    path = tmp_path / "cases.json"
    path.write_text(
        json.dumps([EvalCase(
            case_id="case-1", query="run", expected_test_ids=[referenced_id],
            fault_type=FaultType.NONE,
        ).model_dump(mode="json")]),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="unknown or disabled test_id"):
        load_eval_cases(path, registry)


def test_whitelist_filter_keeps_enabled_known_ids_once() -> None:
    registry = RegistryModel(
        schema_version="1.0",
        entries=[_entry("alpha"), _entry("disabled", enabled=False), _entry("beta")],
    )
    assert registry.filter_allowed(["beta", "unknown", "disabled", "alpha", "beta"]) == [
        "beta", "alpha"
    ]


def test_models_reject_extra_fields_and_duplicate_case_ids(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        RegistryEntry.model_validate({**_entry("known").model_dump(), "unexpected": True})
    with pytest.raises(ValidationError):
        EvalCase.model_validate({
            "case_id": "case-1", "query": "run", "expected_test_ids": ["known"],
            "fault_type": "NONE", "unexpected": True,
        })
    registry = RegistryModel(schema_version="1.0", entries=[_entry("known")])
    path = tmp_path / "cases.json"
    case = {"case_id": "same", "query": "run", "expected_test_ids": ["known"], "fault_type": "NONE"}
    path.write_text(json.dumps([case, case]), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate case_id"):
        load_eval_cases(path, registry)
