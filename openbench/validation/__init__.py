"""Semantic validation for typed, ordered workflow steps."""

from math import isfinite

from pydantic import ValidationError

from openbench.schema import (
    UNITS,
    Aggregate,
    Annotate,
    AssertRange,
    ImportCsv,
    LiteralValue,
    Measure,
    ScaleOffset,
    Workflow,
)


class WorkflowError(ValueError):
    def __init__(self, issues: list[dict]):
        self.issues = issues
        super().__init__(issues[0]["message"])


def issue(path, message, code="SCHEMA_INVALID"):
    return {"field_path": path, "message": message, "code": code}


def bound_value(bound, workflow, parameters):
    if isinstance(bound, LiteralValue):
        return bound.value, bound.unit
    definition = workflow.parameters.get(bound.param)
    if definition is None:
        return None, None
    return parameters.get(bound.param, definition.default), definition.unit


def validate(raw, parameters=None, *, workspace=None):
    try:
        workflow = raw if isinstance(raw, Workflow) else Workflow.model_validate(raw)
    except ValidationError as exc:
        raise WorkflowError(
            [
                issue(".".join(map(str, entry["loc"])), entry["msg"])
                for entry in exc.errors(include_url=False, include_context=False, include_input=False)
            ]
        ) from exc

    from openbench.adapters import FIXTURE_IDS, csv_path, fixture

    parameters = parameters or {}
    errors = []
    seen = set()
    outputs = {}
    checks = set()
    for key in parameters.keys() - workflow.parameters.keys():
        errors.append(issue(f"parameters.{key}", "Declare this parameter before overriding it."))
    for key, value in parameters.items():
        if type(value) not in (float, int) or not isfinite(value):
            errors.append(issue(f"parameters.{key}", "Enter a finite numeric value."))
    if errors:
        raise WorkflowError(errors)
    for alias, resource in workflow.resources.items():
        if resource.fixture not in FIXTURE_IDS:
            errors.append(
                issue(
                    f"resources.{alias}.fixture", "Choose an available simulator fixture.", "MISSING_RESOURCE"
                )
            )

    def read(ref, path, kind=None):
        found = outputs.get(ref.ref)
        if found is None or (kind is not None and found[0] != kind):
            errors.append(issue(path, "Select a compatible output from an earlier enabled step."))
            return None
        return found[1]

    for index, step in enumerate(workflow.steps):
        path = f"steps.{index}"
        if step.id in seen:
            errors.append(issue(f"{path}.id", "Use a unique step ID."))
        seen.add(step.id)
        if not step.enabled:
            continue
        if step.when and step.when.check not in checks:
            errors.append(issue(f"{path}.when.check", "Select an earlier enabled range check."))
        args = step.args
        if isinstance(step, Measure):
            if args.until:
                checks.add(step.id)
                if args.until.lower > args.until.upper:
                    errors.append(
                        issue(f"{path}.args.until.upper", "The upper bound must be at least the lower bound.")
                    )
            resource = workflow.resources.get(step.resource)
            unit = UNITS[args.quantity]
            if resource is None:
                errors.append(issue(f"{path}.resource", "Choose a declared resource.", "MISSING_RESOURCE"))
            elif resource.fixture in FIXTURE_IDS and fixture(resource.fixture)["unit"] != unit:
                errors.append(
                    issue(
                        f"{path}.args.quantity",
                        "Choose a fixture with the measurement unit.",
                        "UNIT_MISMATCH",
                    )
                )
            outputs[f"{step.id}.samples"] = ("samples", unit)
        elif isinstance(step, ImportCsv):
            try:
                csv_path(workspace, args.file)
            except ValueError as exc:
                errors.append(issue(f"{path}.args.file", str(exc)))
            outputs[f"{step.id}.samples"] = ("samples", args.unit)
        elif isinstance(step, Aggregate):
            unit = read(args.input, f"{path}.args.input", "samples")
            if unit is not None:
                outputs[f"{step.id}.value"] = ("value", unit)
        elif isinstance(step, ScaleOffset):
            unit = read(args.input, f"{path}.args.input", "value")
            if unit is not None:
                if args.offset.unit != unit:
                    errors.append(
                        issue(f"{path}.args.offset.unit", f"Use {unit} to match the input.", "UNIT_MISMATCH")
                    )
                outputs[f"{step.id}.value"] = ("value", unit)
        elif isinstance(step, AssertRange):
            checks.add(step.id)
            unit = read(args.input, f"{path}.args.input", "value")
            limits = []
            for key in ("lower", "upper"):
                value, bound_unit = bound_value(getattr(args, key), workflow, parameters)
                limits.append(value)
                if bound_unit is None:
                    errors.append(issue(f"{path}.args.{key}", "Choose a declared numeric parameter."))
                elif unit is not None and unit != bound_unit:
                    errors.append(
                        issue(f"{path}.args.{key}", f"Use {unit} to match the input.", "UNIT_MISMATCH")
                    )
            lower, upper = limits
            if (
                lower is not None
                and upper is not None
                and (lower > upper or (lower == upper and not args.inclusive))
            ):
                errors.append(issue(f"{path}.args.upper", "Enter bounds that form a nonempty range."))
        elif isinstance(step, Annotate):
            read(args.source, f"{path}.args.source")
    if errors:
        raise WorkflowError(errors)
    return workflow
