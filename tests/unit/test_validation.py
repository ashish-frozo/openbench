from copy import deepcopy

import pytest

from openbench.adapters import template
from openbench.schema import digest, load_yaml, workflow_schema
from openbench.validation import WorkflowError, validate


def test_voltage_example_and_schema():
    workflow = validate(template("voltage-stability"))
    assert workflow.steps[0].args.count == 5
    assert workflow_schema()["properties"]["steps"]["maxItems"] == 100


@pytest.mark.parametrize(
    ("change", "path"),
    [
        (lambda d: d["steps"].reverse(), "steps.2.args.input"),
        (lambda d: d["parameters"]["min_v"].update(unit="A"), "steps.2.args.lower"),
        (lambda d: d["parameters"]["min_v"].update(default=5), "steps.2.args.upper"),
        (lambda d: d["steps"][0].update(enabled=False), "steps.1.args.input"),
        (lambda d: d["steps"][0]["args"].update(count=1001), "steps.0.measure.args.count"),
    ],
)
def test_invalid_workflows(change, path):
    raw = deepcopy(template("voltage-stability"))
    change(raw)
    with pytest.raises(WorkflowError) as error:
        validate(raw)
    assert error.value.issues[0]["field_path"] == path


@pytest.mark.parametrize(
    "source",
    [
        "{oops:",
        "a: 1\na: 2",
        "a: &a [1]\nb: *a",
        "a: !!python/object:evil {}",
        "x" * 131073,
    ],
)
def test_rejects_malformed_or_unbounded_yaml(source):
    with pytest.raises(ValueError):
        load_yaml(source)


def test_canonical_digest_normalizes_order_and_equivalent_decimals():
    assert digest({"b": [1, -0.0], "a": 3.20}) == digest({"a": 3.2, "b": [1.0, 0]})
