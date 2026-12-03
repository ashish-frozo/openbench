"""Versioned workflow schema and bounded YAML interchange."""

import hashlib
import json
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints

Unit = Literal["V", "A", "ohm", "degC", "Hz", "ms", "dimensionless"]
Quantity = Literal["voltage_dc", "current_dc", "resistance", "temperature", "frequency"]
UNITS = {"voltage_dc": "V", "current_dc": "A", "resistance": "ohm", "temperature": "degC", "frequency": "Hz"}
Id = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,63}$")]
Text = Annotated[str, StringConstraints(max_length=2000)]
ReferenceName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,63}\.[a-z_]+$")]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Reference(Model):
    ref: ReferenceName


class ParameterReference(Model):
    param: Id


class LiteralValue(Model):
    value: FiniteFloat
    unit: Unit


class Parameter(Model):
    type: Literal["number"]
    unit: Unit
    default: FiniteFloat


class Resource(Model):
    adapter: Literal["simulated-meter"]
    fixture: Id


class Condition(Model):
    check: Id
    status: Literal["PASS", "FAIL"]


class Step(Model):
    when: Condition | None = None
    id: Id
    label: Text | None = None
    enabled: bool = True
    timeout_ms: int = Field(2000, ge=1, le=120000)


class StopRange(Model):
    lower: FiniteFloat
    upper: FiniteFloat


class MeasureArgs(Model):
    quantity: Quantity
    count: int = Field(1, ge=1, le=1000)
    interval_ms: int = Field(0, ge=0, le=120000)
    until: StopRange | None = None


class Measure(Step):
    type: Literal["measure"]
    resource: Id
    args: MeasureArgs


class CsvArgs(Model):
    source_name: Annotated[str, StringConstraints(min_length=1, max_length=255)] | None = None
    file: Annotated[str, StringConstraints(min_length=1, max_length=240)]
    column: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    unit: Unit


class ImportCsv(Step):
    type: Literal["import_csv"]
    args: CsvArgs


class AggregateArgs(Model):
    operation: Literal["mean", "min", "max", "median", "stddev", "rms", "fft_peak_amplitude", "fit_intercept"]
    input: Reference


class InterpolateArgs(Model):
    operation: Literal["interpolate"]
    input: Reference
    index: FiniteFloat


class MovingAverageArgs(Model):
    operation: Literal["moving_average"]
    input: Reference
    window: int = Field(ge=1, le=10000)


class LowPassArgs(Model):
    operation: Literal["first_order_lowpass"]
    input: Reference
    interval_s: FiniteFloat = Field(gt=0)
    time_constant_s: FiniteFloat = Field(gt=0)


class PidArgs(Model):
    operation: Literal["pid"]
    input: Reference
    interval_s: FiniteFloat = Field(gt=0)
    setpoint: FiniteFloat
    kp: FiniteFloat
    ki: FiniteFloat
    kd: FiniteFloat


class FuzzyArgs(Model):
    operation: Literal["fuzzy"]
    input: Reference
    setpoint: FiniteFloat
    error_span: FiniteFloat = Field(gt=0)
    output_span: FiniteFloat = Field(gt=0)


class LinearSystemArgs(Model):
    operation: Literal["solve_2x2"]
    input: Reference
    a11: FiniteFloat
    a12: FiniteFloat
    a21: FiniteFloat
    a22: FiniteFloat
    component: Literal[1, 2]


class Aggregate(Step):
    type: Literal["aggregate"]
    args: Annotated[
        AggregateArgs
        | InterpolateArgs
        | MovingAverageArgs
        | LowPassArgs
        | PidArgs
        | FuzzyArgs
        | LinearSystemArgs,
        Field(discriminator="operation"),
    ]


class ScaleOffsetArgs(Model):
    input: Reference
    scale: FiniteFloat
    offset: LiteralValue


class ScaleOffset(Step):
    type: Literal["scale_offset"]
    args: ScaleOffsetArgs


class RangeArgs(Model):
    input: Reference
    lower: ParameterReference | LiteralValue
    upper: ParameterReference | LiteralValue
    inclusive: bool = True


class AssertRange(Step):
    type: Literal["assert_range"]
    args: RangeArgs


class WaitArgs(Model):
    duration_ms: int = Field(ge=0, le=120000)


class Wait(Step):
    type: Literal["wait"]
    args: WaitArgs


class NoteArgs(Model):
    text: Text


class Note(Step):
    type: Literal["note"]
    args: NoteArgs


class AnnotateArgs(Model):
    source: Reference
    label: Text


class Annotate(Step):
    type: Literal["annotate"]
    args: AnnotateArgs


class ReportArgs(Model):
    title: Text | None = None


class Report(Step):
    type: Literal["report"]
    args: ReportArgs = Field(default_factory=ReportArgs)


WorkflowStep = Annotated[
    Measure | ImportCsv | Aggregate | ScaleOffset | AssertRange | Wait | Note | Annotate | Report,
    Field(discriminator="type"),
]


class Workflow(Model):
    schema_version: Literal["1.0"]
    id: Id
    name: Annotated[str, StringConstraints(min_length=1, max_length=160)]
    description: Text = ""
    mode: Literal["simulation"] = "simulation"
    resources: dict[Id, Resource] = Field(default_factory=dict, max_length=100)
    parameters: dict[Id, Parameter] = Field(default_factory=dict, max_length=100)
    steps: list[WorkflowStep] = Field(default_factory=list, max_length=100)
    metadata: dict[Id, Text] = Field(default_factory=dict, max_length=100)


MAX_YAML_BYTES = 131072


class WorkflowLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        keys = set()
        for key, _ in node.value:
            if not isinstance(key, yaml.ScalarNode) or key.tag != "tag:yaml.org,2002:str":
                raise ValueError("Workflow keys must be strings.")
            if key.value in keys:
                raise ValueError(f"Duplicate key {key.value!r}.")
            keys.add(key.value)
        return super().construct_mapping(node, deep)


def load_yaml(source: str) -> dict:
    if len(source.encode("utf-8")) > MAX_YAML_BYTES:
        raise ValueError("Workflow exceeds 128 KiB.")
    depth = 0
    try:
        for event in yaml.parse(source, Loader=WorkflowLoader):
            if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None):
                raise ValueError("YAML anchors and aliases are unavailable in workflows.")
            if getattr(event, "tag", None):
                raise ValueError("Explicit YAML tags are unavailable in workflows.")
            if isinstance(event, (yaml.MappingStartEvent, yaml.SequenceStartEvent)):
                depth += 1
                if depth > 24:
                    raise ValueError("Workflow nesting exceeds 24 levels.")
            elif isinstance(event, (yaml.MappingEndEvent, yaml.SequenceEndEvent)):
                depth -= 1
        data = yaml.load(source, Loader=WorkflowLoader)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        raise ValueError(f"Invalid YAML{where}: {getattr(exc, 'problem', 'check syntax')}.") from exc
    if not isinstance(data, dict):
        raise ValueError("Workflow must be a YAML mapping.")
    return data


def dump_yaml(workflow: Workflow) -> str:
    return yaml.safe_dump(workflow.model_dump(mode="json", exclude_none=True), sort_keys=False)


def canonical_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value) -> str:
    def normalize(item):
        if isinstance(item, dict):
            return {key: normalize(value) for key, value in item.items()}
        if isinstance(item, (list, tuple)):
            return [normalize(value) for value in item]
        if isinstance(item, float) and item.is_integer():
            return int(item)
        return item

    return hashlib.sha256(canonical_json(normalize(value)).encode("utf-8")).hexdigest()


def workflow_schema() -> dict:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **Workflow.model_json_schema(),
    }
