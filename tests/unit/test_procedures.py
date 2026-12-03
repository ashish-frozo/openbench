import pytest
from pydantic import ValidationError

from openbench.api.procedures import ProcedureLibrary


def library():
    return {
        "format": "openbench-procedures",
        "version": 1,
        "procedures": [
            {
                "name": "Mean reading",
                "inputs": [{"name": "samples", "ref": "sensor.samples", "unit": "V"}],
                "outputs": [{"name": "mean", "ref": "avg.value"}],
                "steps": [
                    {
                        "type": "aggregate",
                        "id": "avg",
                        "args": {"operation": "mean", "input": {"ref": "sensor.samples"}},
                    }
                ],
                "resources": {},
                "parameters": {},
            }
        ],
    }


def test_library_rejects_incomplete_or_ambiguous_ports():
    raw = library()
    assert ProcedureLibrary.model_validate(raw).procedures[0].outputs[0].name == "mean"
    for field, value in (
        ("inputs", []),
        ("inputs", [{"name": "data", "ref": "sensor.samples"}]),
        ("outputs", [{"name": "mean", "ref": "typo.value"}]),
        ("outputs", raw["procedures"][0]["outputs"] * 2),
    ):
        with pytest.raises(ValidationError):
            ProcedureLibrary.model_validate({**raw, "procedures": [{**raw["procedures"][0], field: value}]})


def test_library_rejects_unknown_format_and_executable_steps():
    raw = library()
    with pytest.raises(ValidationError):
        ProcedureLibrary.model_validate({**raw, "version": 2})
    raw["procedures"][0]["steps"] = [{"type": "python", "id": "run", "args": {"code": "pass"}}]
    with pytest.raises(ValidationError):
        ProcedureLibrary.model_validate(raw)


def test_bounded_measurements_produce_a_status_alongside_samples():
    raw = library()
    procedure = raw["procedures"][0]
    measure = {
        "type": "measure",
        "id": "sensor",
        "resource": "meter",
        "when": None,
        "args": {"quantity": "voltage_dc", "until": {"lower": 3.2, "upper": 3.4}},
    }
    procedure["resources"] = {"meter": {"adapter": "simulated-meter", "fixture": "voltage-normal-v1"}}
    procedure["steps"].insert(0, measure)
    procedure["steps"][1]["when"] = {"check": "sensor", "status": "PASS"}
    procedure["inputs"] = []
    procedure["outputs"] += [
        {"name": "ready", "ref": "sensor.status"},
        {"name": "raw", "ref": "sensor.samples"},
    ]
    assert ProcedureLibrary.model_validate(raw).procedures[0].steps[0].when is None
    measure["args"]["until"] = None
    with pytest.raises(ValidationError, match="earlier enabled output"):
        ProcedureLibrary.model_validate(raw)
    procedure["steps"][1]["when"] = None
    procedure["outputs"].pop(1)
    assert ProcedureLibrary.model_validate(raw).procedures[0].steps[0].args.until is None
