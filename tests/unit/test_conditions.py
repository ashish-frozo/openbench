import pytest

from openbench.adapters import template
from openbench.engine import execute, snapshot
from openbench.validation import WorkflowError, validate


@pytest.mark.parametrize("lower, path", [(3.2, "PASS"), (3.31, "FAIL")])
def test_conditional_paths_and_skipped_input(tmp_path, lower, path):
    raw = template("voltage-stability")
    raw["parameters"]["min_v"]["default"] = lower
    raw["steps"][0]["args"]["interval_ms"] = 0
    raw["steps"] += [
        {**raw["steps"][0], "id": "retry", "when": {"check": "limits", "status": "FAIL"}},
        {
            "type": "aggregate",
            "id": "retry-mean",
            "args": {"operation": "mean", "input": {"ref": "retry.samples"}},
        },
        {
            "type": "note",
            "id": "pass-path",
            "args": {"text": "In range"},
            "when": {"check": "limits", "status": "PASS"},
        },
        {"type": "note", "id": "done", "args": {"text": "Finished either path"}},
    ]
    run = execute(snapshot(validate(raw), {}, 42), tmp_path)
    retry, mean, passed, done = run["steps"][-4:]
    assert run["verdict"] == path and done["status"] == "PASS"
    if path == "PASS":
        assert retry["reason_code"] == "CONDITION_FALSE"
        assert mean["reason_code"] == "INPUT_SKIPPED"
        assert passed["status"] == "PASS"
    else:
        assert retry["status"] == mean["status"] == "PASS"
        assert passed["reason_code"] == "CONDITION_FALSE"


@pytest.mark.parametrize("check", ["future-check", "readings", "note"])
def test_condition_requires_earlier_enabled_check(check):
    raw = template("voltage-stability")
    raw["steps"][-1]["when"] = {"check": check, "status": "PASS"}
    with pytest.raises(WorkflowError, match="earlier enabled range check"):
        validate(raw)
