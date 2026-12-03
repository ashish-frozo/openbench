"""Typed response shapes for workspace and execution resources."""

from typing import Literal, NotRequired, TypedDict

from openbench.schema import Workflow
from openbench.schema.evidence import Event, Sample, StepResult, Verdict


class Health(TypedDict):
    version: str
    ready: bool


class Template(TypedDict):
    id: str
    name: str
    description: str


class ProjectSummary(TypedDict):
    id: str
    name: str
    created_at: str
    revision: int


class ProjectMetadata(ProjectSummary):
    schema_version: Literal["1.0"]
    description: str


class ProjectWorkflow(ProjectSummary):
    hash: str
    workflow: Workflow


class Issue(TypedDict):
    field_path: str
    code: str
    message: str


class Validation(TypedDict):
    valid: bool
    errors: list[Issue]
    warnings: list[Issue]


class RunSummary(TypedDict):
    id: str
    state: Literal["queued", "running", "completed", "failed_infrastructure", "canceled"]
    created_at: str
    mode: Literal["simulation"]
    verdict: Verdict | None
    workflow_sha256: str
    duration_ms: NotRequired[int | None]


class RunRecord(RunSummary):
    schema_version: Literal["1.0"]
    project_id: str
    workflow: Workflow
    engine_version: str
    environment: dict[str, str]
    mode_label: str
    fixture_hashes: dict[str, str]
    csv_hashes: NotRequired[dict[str, str]]
    source_revision: str | None
    seed: int
    parameters: dict[str, float]
    reproduction_command: NotRequired[str]
    reason_code: str | None
    steps: list[StepResult]
    samples: list[Sample]
    events: list[Event]
    started_at: NotRequired[str]
    finished_at: NotRequired[str]
    message: NotRequired[str]
    report_title: NotRequired[str | None]
    artifacts: NotRequired[dict[str, dict]]


class CopilotMetrics(TypedDict):
    elapsed_ms: int
    prompt_tokens: NotRequired[int]
    completion_tokens: NotRequired[int]
    estimated_usd: NotRequired[float]


class Draft(TypedDict):
    provider: str
    workflow: Workflow
    warnings: list[str]
    metrics: CopilotMetrics


class Explanation(TypedDict):
    provider: str
    explanation: str
    metrics: CopilotMetrics
