"""Versioned interchange schema for terminal run.json evidence."""

from typing import Literal, NotRequired, TypedDict

from pydantic import TypeAdapter

from openbench.schema import Unit, Workflow

Verdict = Literal["PASS", "FAIL", "ERROR", "CANCELED"]
StepStatus = Literal["PASS", "FAIL", "ERROR", "CANCELED", "SKIPPED"]
State = Literal["completed", "failed_infrastructure", "canceled"]


class Limit(TypedDict):
    lower: float
    upper: float
    inclusive: bool


class StepResult(TypedDict):
    step_id: str
    attempt: int
    status: StepStatus
    type: str
    duration_ms: int
    output: NotRequired[float | str | dict | None]
    unit: NotRequired[Unit]
    limit: NotRequired[Limit]
    source: NotRequired[str]
    reason_code: NotRequired[str]
    message: NotRequired[str]
    quantity: NotRequired[str | None]
    resource: NotRequired[str]
    fixture_hash: NotRequired[str]


class Sample(TypedDict):
    run_id: str
    step_id: str
    index: int
    value: float
    unit: Unit
    timestamp: str
    relative_ms: int
    synthetic: bool
    resource: str
    fixture_hash: str | None
    workflow_sha256: str
    mode: Literal["simulation"]


class Event(TypedDict):
    seq: int
    type: str
    timestamp: str
    relative_ms: int
    run_id: str
    payload: dict


class RunEvidence(TypedDict):
    schema_version: Literal["1.0"]
    id: str
    workflow: Workflow
    workflow_sha256: str
    engine_version: str
    environment: dict[str, str]
    mode: Literal["simulation"]
    mode_label: str
    fixture_hashes: dict[str, str]
    csv_hashes: NotRequired[dict[str, str]]
    source_revision: str | None
    seed: int
    parameters: dict[str, float]
    reproduction_command: str
    created_at: str
    started_at: NotRequired[str]
    finished_at: str
    duration_ms: NotRequired[int]
    state: State
    verdict: Verdict
    reason_code: str | None
    steps: list[StepResult]
    samples: list[Sample]
    events: list[Event]
    message: NotRequired[str]
    report_title: NotRequired[str | None]
    project_id: NotRequired[str]


RUN_EVIDENCE = TypeAdapter(RunEvidence)


def run_schema():
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **RUN_EVIDENCE.json_schema(),
    }
