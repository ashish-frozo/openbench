"""Data-only, versioned interchange for editable workflow procedures."""

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from openbench.schema import Id, Model, Parameter, ReferenceName, Resource, Unit, WorkflowStep

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class Port(Model):
    name: Name
    ref: ReferenceName


class InputPort(Port):
    unit: Unit | None = None


class Procedure(Model):
    name: Name
    steps: list[WorkflowStep] = Field(min_length=1, max_length=100)
    resources: dict[Id, Resource] = Field(max_length=100)
    parameters: dict[Id, Parameter] = Field(max_length=100)
    inputs: list[InputPort] = Field(max_length=200)
    outputs: list[Port] = Field(max_length=200)

    @model_validator(mode="after")
    def check_ports(self):
        for ports in (self.inputs, self.outputs):
            if len({port.name for port in ports}) != len(ports) or len({p.ref for p in ports}) != len(ports):
                raise ValueError("Each port needs a unique name and source within its direction.")
        ids = {step.id for step in self.steps}
        if len(ids) != len(self.steps):
            raise ValueError("Procedure step IDs must be unique.")
        required = set()
        produced = set()
        for step in self.steps:
            refs = []
            if step.type == "measure" and step.resource not in self.resources:
                raise ValueError(f"Include the resource used by {step.id}.")
            if step.type == "assert_range":
                for bound in (step.args.lower, step.args.upper):
                    if hasattr(bound, "param") and bound.param not in self.parameters:
                        raise ValueError(f"Include the parameter used by {step.id}.")
            if step.when:
                refs.append(f"{step.when.check}.status")
            for name in ("input", "source"):
                source = getattr(step.args, name, None)
                if source is not None:
                    refs.append(source.ref)
            for ref in refs:
                if ref.split(".")[0] in ids:
                    if ref not in produced:
                        raise ValueError(f"Use an earlier enabled output for {ref}.")
                else:
                    required.add(ref)
            if step.enabled:
                if step.type == "measure" and step.args.until is not None:
                    produced.add(f"{step.id}.status")
                suffix = {
                    "measure": "samples",
                    "import_csv": "samples",
                    "aggregate": "value",
                    "scale_offset": "value",
                    "assert_range": "status",
                }.get(step.type)
                if suffix:
                    produced.add(f"{step.id}.{suffix}")
        if {p.ref for p in self.inputs} != required:
            raise ValueError("Declare each external dependency as an input.")
        if any(p.ref not in produced for p in self.outputs):
            raise ValueError("Each output must point to an enabled procedure step.")
        for port in self.inputs:
            suffix = port.ref.split(".")[1]
            if suffix not in ("samples", "value", "status") or (suffix == "status") != (port.unit is None):
                raise ValueError("Declare the unit of every numeric input and use status for checks.")
        return self


class ProcedureLibrary(Model):
    format: Literal["openbench-procedures"]
    version: Literal[1]
    procedures: list[Procedure] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def check_names(self):
        if len({item.name for item in self.procedures}) != len(self.procedures):
            raise ValueError("Each procedure needs a unique name.")
        return self
