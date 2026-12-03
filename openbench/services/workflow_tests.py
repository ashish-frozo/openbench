"""Run declarative test cases against a workflow using its simulator."""

from math import isclose

from pydantic import Field, FiniteFloat

from openbench.engine import execute, load_workflow, prepare
from openbench.schema import Id, Model, Workflow
from openbench.schema.evidence import StepStatus, Verdict


class StepExpectation(Model):
    status: StepStatus
    value: FiniteFloat | None = None
    abs_tol: FiniteFloat = Field(default=0, ge=0)


class Case(Model):
    verdict: Verdict
    fixtures: dict[Id, Id] = Field(default_factory=dict)
    parameters: dict[Id, FiniteFloat] = Field(default_factory=dict)
    seed: int = 42
    steps: dict[Id, StepExpectation] = Field(default_factory=dict)


class Suite(Model):
    cases: dict[Id, Case] = Field(min_length=1, max_length=100)


def run_suite(workflow_path, suite_path):
    workflow = Workflow.model_validate(load_workflow(workflow_path))
    suite = Suite.model_validate(load_workflow(suite_path))
    rows = []
    for name, case in suite.cases.items():
        raw = workflow.model_dump(mode="json", exclude_none=True)
        for resource, fixture in case.fixtures.items():
            if resource not in raw["resources"]:
                raise ValueError(f"{name}: unknown resource {resource!r}")
            raw["resources"][resource]["fixture"] = fixture
        result = prepare(raw, workflow_path.parent, case.parameters, case.seed)
        execute(result, workflow_path.parent)
        failures = []
        if result["verdict"] != case.verdict:
            failures.append(f"expected verdict {case.verdict}, got {result['verdict']}")
        actual = {step["step_id"]: step for step in result["steps"]}
        for step_id, expected in case.steps.items():
            step = actual.get(step_id)
            if step is None:
                failures.append(f"{step_id}: no result")
                continue
            if step["status"] != expected.status:
                failures.append(f"{step_id}: expected {expected.status}, got {step['status']}")
            if expected.value is not None:
                value = step.get("output")
                if type(value) not in (float, int) or not isclose(
                    value, expected.value, rel_tol=0, abs_tol=expected.abs_tol
                ):
                    failures.append(
                        f"{step_id}: expected {expected.value} ± {expected.abs_tol}, got {value!r}"
                    )
        rows.append({"case": name, "verdict": result["verdict"], "failures": failures})
    return rows
