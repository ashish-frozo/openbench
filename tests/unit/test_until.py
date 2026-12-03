import pytest

from openbench.adapters import template
from openbench.engine import execute, snapshot
from openbench.validation import WorkflowError, validate


def acquisition(target, count=5):
    raw = template("voltage-stability")
    meter = raw["steps"][0]
    meter["args"].update(count=count, interval_ms=0, until={"lower": target, "upper": target})
    raw["steps"] = [
        meter,
        {
            "id": "exhausted",
            "type": "note",
            "args": {"text": "No match"},
            "when": {"check": meter["id"], "status": "FAIL"},
        },
    ]
    return raw


@pytest.mark.parametrize(
    "target, count, status, attempts", [(3.29, 5, "PASS", 1), (3.3, 3, "PASS", 3), (10, 3, "FAIL", 3)]
)
def test_sample_until_target(tmp_path, target, count, status, attempts):
    run = execute(snapshot(validate(acquisition(target, count)), {}, 42), tmp_path)
    assert run["verdict"] == status
    assert run["steps"][0]["output"]["count"] == attempts
    assert [s["index"] for s in run["samples"]] == list(range(attempts))
    assert run["steps"][1]["status"] == ("PASS" if status == "FAIL" else "SKIPPED")
    if status == "FAIL":
        assert run["reason_code"] == "RANGE_NOT_REACHED"
    else:
        assert run["samples"][-1]["value"] == target


def test_until_timeout_retains_samples(tmp_path):
    raw = acquisition(10)
    raw["steps"][0].update(timeout_ms=25)
    raw["steps"][0]["args"]["interval_ms"] = 500
    run = execute(snapshot(validate(raw), {}, 42), tmp_path)
    assert (run["verdict"], run["reason_code"]) == ("ERROR", "READ_TIMEOUT")
    assert len(run["samples"]) == 1


def test_until_rejects_inverted_bounds():
    raw = acquisition(10)
    raw["steps"][0]["args"]["until"]["upper"] = 0
    with pytest.raises(WorkflowError, match="upper bound"):
        validate(raw)
