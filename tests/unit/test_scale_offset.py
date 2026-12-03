import pytest

from openbench.adapters import template
from openbench.engine import execute, snapshot
from openbench.validation import WorkflowError, validate


def calculation():
    raw = template("voltage-stability")
    raw["steps"][0]["args"]["interval_ms"] = 0
    raw["steps"].insert(
        2,
        {
            "id": "adjust",
            "type": "scale_offset",
            "args": {
                "input": {"ref": "mean.value"},
                "scale": -2.0,
                "offset": {"value": 9.9, "unit": "V"},
            },
        },
    )
    raw["steps"][3]["args"]["input"] = {"ref": "adjust.value"}
    return raw


def test_scale_offset_routes_to_check_limits(tmp_path):
    run = execute(snapshot(validate(calculation()), {}, 42), tmp_path)
    value = run["steps"][2]
    assert (value["source"], value["output"], value["unit"]) == ("mean.value", 3.3, "V")
    assert run["steps"][3]["source"] == "adjust.value"
    assert run["verdict"] == "PASS"


def test_scale_offset_rejects_wrong_unit():
    raw = calculation()
    raw["steps"][2]["args"]["offset"]["unit"] = "A"
    with pytest.raises(WorkflowError) as error:
        validate(raw)
    assert error.value.issues[0]["code"] == "UNIT_MISMATCH"


def test_scale_offset_rejects_nonfinite_output(tmp_path):
    raw = calculation()
    raw["steps"][2]["args"]["scale"] = 1e308
    run = execute(snapshot(validate(raw), {}, 42), tmp_path)
    assert run["reason_code"] == "BAD_SAMPLE"
    assert run["steps"][-1]["step_id"] == "adjust"
