"""Same-origin loopback API for the local workbench."""

import asyncio
import hashlib
import hmac
import json
import secrets
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field, FiniteFloat, StringConstraints

from openbench import __version__
from openbench.adapters import CSV_LIMIT, FIXTURE_IDS, TEMPLATE_IDS, fixture, inspect_csv, template
from openbench.ai import (
    ComposerError,
    ConfiguredProvider,
    OfflineComposer,
    evidence_for,
    find_templates,
    proposal,
)
from openbench.api.contracts import (
    Draft,
    Explanation,
    Health,
    ProjectMetadata,
    ProjectSummary,
    ProjectWorkflow,
    RunRecord,
    RunSummary,
    Template,
    Validation,
)
from openbench.api.procedures import ProcedureLibrary
from openbench.schema import Id, Model, dump_yaml, load_yaml
from openbench.services.compare import compare
from openbench.services.operator import source_bundle
from openbench.services.reports import ARTIFACTS, atomic_write
from openbench.services.store import TERMINAL, Conflict, Missing, Store
from openbench.validation import WorkflowError, issue, validate

MAX_BODY = 170000
STATIC = Path(__file__).resolve().parents[1] / "static"
RunId = Annotated[str, StringConstraints(pattern=r"^[a-f0-9-]{36}$")]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=2000)]


class AdvanceRequest(Model):
    ticket: int = Field(ge=1)


class RunRequest(Model):
    debug: bool = False
    snapshot_hash: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    idempotency_key: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    mode: Literal["simulation", "live"] = "simulation"
    seed: int = Field(42, ge=-2147483648, le=2147483647)
    source_revision: Annotated[str, StringConstraints(max_length=100)] | None = None
    parameters: dict[Id, FiniteFloat] = Field(default_factory=dict, max_length=100)


class CreateProject(Model):
    template: str | None = None
    workflow: dict | None = None


class ImportProject(Model):
    yaml: str = Field(max_length=131072)


class SaveProject(Model):
    expected_revision: int = Field(ge=1)
    workflow: dict


class ValidateWorkflow(Model):
    workflow: dict


class CompareRequest(Model):
    baseline_id: RunId
    candidate_id: RunId


class BaselineRequest(Model):
    run_id: RunId
    approved: bool
    note: ShortText


class DraftRequest(Model):
    prompt: ShortText
    provider: Literal["offline", "configured", "local"] = "offline"


class ExplainRequest(Model):
    run_id: RunId
    question: ShortText = "Explain this run."
    provider: Literal["offline", "configured", "local"] = "offline"


def error(status, code, message, field_path=""):
    return JSONResponse({"error": issue(field_path, message, code)}, status_code=status)


def create_app(workspace, port=8765):
    store = Store(workspace)
    token = secrets.token_urlsafe(32)
    allowed_hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
    allowed_origins = {f"http://{host}" for host in allowed_hosts}
    ai_lock = threading.Lock()
    ai = {"last": 0.0, "provider": None}

    @asynccontextmanager
    async def lifespan(_app):
        await asyncio.to_thread(store.acquire)
        try:
            yield
        finally:
            await asyncio.to_thread(store.shutdown)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store = store

    @app.middleware("http")
    async def local_session(request, call_next):
        if request.headers.get("host") not in allowed_hosts:
            return error(403, "LOCAL_SESSION", "Open the workbench using its loopback address.")
        origin = request.headers.get("origin")
        if origin and origin not in allowed_origins:
            return error(403, "LOCAL_SESSION", "Cross-origin requests are unavailable.")
        if request.url.path.startswith("/api/") and request.url.path != "/api/health":
            if not hmac.compare_digest(request.cookies.get("openbench_session", "").encode(), token.encode()):
                return error(401, "LOCAL_SESSION", "Reload the workbench to establish a local session.")
            if request.method not in ("GET", "HEAD"):
                if origin not in allowed_origins or request.headers.get("x-openbench") != "workspace":
                    return error(403, "LOCAL_SESSION", "Open the workbench to make changes.")
                declared = request.headers.get("content-length")
                limit = CSV_LIMIT if request.url.path.endswith("/data/csv") else MAX_BODY
                if declared and (
                    not declared.isascii()
                    or not declared.isdecimal()
                    or len(declared) > 8
                    or int(declared) > limit
                ):
                    return error(413, "SCHEMA_INVALID", "The request exceeds the import size limit.")
                if request.headers.get("transfer-encoding"):
                    return error(411, "SCHEMA_INVALID", "Send a bounded request with Content-Length.")
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:"
        )
        if request.url.path.startswith("/api/") or request.url.path == "/":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(WorkflowError)
    async def workflow_error(_, exc):
        return JSONResponse({"error": exc.issues[0], "errors": exc.issues}, status_code=422)

    @app.exception_handler(RequestValidationError)
    async def shape_error(_, exc):
        items = [issue(".".join(str(part) for part in item["loc"]), item["msg"]) for item in exc.errors()]
        return JSONResponse({"error": items[0], "errors": items}, status_code=422)

    @app.exception_handler(Conflict)
    async def conflict_error(_, exc):
        return error(409, "CONFLICT", str(exc))

    @app.exception_handler(Missing)
    async def missing_error(_, exc):
        return error(404, "NOT_FOUND", exc.args[0])

    @app.exception_handler(ComposerError)
    async def composer_error(_, exc):
        return error(422, "COPILOT_REJECTED", str(exc))

    @app.exception_handler(ValueError)
    async def invalid_error(_, exc):
        return error(422, "SCHEMA_INVALID", str(exc))

    @app.get("/")
    def home():
        page = STATIC / "index.html"
        response = (
            FileResponse(page)
            if page.is_file()
            else HTMLResponse(
                "<h1>OpenBench</h1><p>Build the web application with npm run build.</p>", status_code=503
            )
        )
        response.set_cookie("openbench_session", token, httponly=True, samesite="strict")
        return response

    if (STATIC / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    @app.get(
        "/api/health",
        response_model=Health,
        response_model_exclude_none=False,
        response_model_exclude_unset=True,
    )
    def health():
        return {"version": __version__, "ready": True}

    @app.get(
        "/api/templates",
        response_model=list[Template],
        response_model_exclude_none=False,
        response_model_exclude_unset=True,
    )
    def templates():
        return [
            {"id": key, "name": raw["name"], "description": raw["description"]}
            for key in TEMPLATE_IDS
            if (raw := template(key))
        ]

    @app.get("/api/fixtures")
    def fixtures():
        allowed = {"id", "unit", "type", "mode", "error"}
        return [
            {key: value for key, value in fixture(name).items() if key in allowed} for name in FIXTURE_IDS
        ]

    @app.get(
        "/api/projects",
        response_model=list[ProjectSummary],
        response_model_exclude_none=False,
        response_model_exclude_unset=True,
    )
    def all_projects():
        return store.projects()

    @app.post(
        "/api/projects",
        response_model=ProjectWorkflow,
        response_model_exclude_none=False,
        response_model_exclude_unset=True,
        status_code=201,
    )
    def new_project(body: CreateProject):
        if body.template is not None and body.workflow is not None:
            raise ValueError("Provide a template or a workflow.")
        starter = body.template is not None
        raw = (
            template(body.template)
            if starter
            else (
                body.workflow
                if body.workflow is not None
                else {"schema_version": "1.0", "id": "untitled", "name": "Untitled workflow", "steps": []}
            )
        )
        return store.create_project(raw, starter)

    @app.post(
        "/api/projects/import",
        response_model=ProjectWorkflow,
        response_model_exclude_none=False,
        response_model_exclude_unset=True,
        status_code=201,
    )
    def import_project(body: ImportProject):
        return store.create_project(load_yaml(body.yaml))

    @app.get(
        "/api/projects/{project_id}",
        response_model=ProjectMetadata,
        response_model_exclude_none=False,
        response_model_exclude_unset=True,
    )
    def get_project(project_id: RunId):
        return store.project(project_id)

    @app.get(
        "/api/projects/{project_id}/workflow",
        response_model=ProjectWorkflow,
        response_model_exclude_none=False,
        response_model_exclude_unset=True,
    )
    def get_workflow(project_id: RunId):
        return store.workflow(project_id)

    @app.get("/api/projects/{project_id}/operator-source.zip")
    def get_operator_source(project_id: RunId):
        raw = store.workflow(project_id)["workflow"]
        return Response(
            source_bundle(raw, store.workspace),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="operator-source.zip"'},
        )

    @app.get("/api/projects/{project_id}/workflow.yaml")
    def get_yaml(project_id: RunId):
        return Response(
            store.yaml_export(project_id, dump_yaml),
            media_type="application/yaml",
            headers={"Content-Disposition": 'attachment; filename="workflow.yaml"'},
        )

    @app.put(
        "/api/projects/{project_id}/workflow",
        response_model=ProjectWorkflow,
        response_model_exclude_none=False,
        response_model_exclude_unset=True,
    )
    def save_workflow(project_id: RunId, body: SaveProject):
        return store.save(project_id, body.expected_revision, body.workflow)

    @app.post(
        "/api/workflows/validate",
        response_model=Validation,
        response_model_exclude_none=False,
        response_model_exclude_unset=True,
    )
    def check_workflow(body: ValidateWorkflow):
        workflow = validate(body.workflow, workspace=store.workspace)
        warnings = [] if workflow.steps else [issue("steps", "Add a step before running.")]
        return {"valid": True, "errors": [], "warnings": warnings}

    @app.post("/api/procedures/validate", response_model_exclude_none=True, response_model_exclude_unset=True)
    def check_procedures(body: ProcedureLibrary) -> ProcedureLibrary:
        return body

    @app.post("/api/projects/{project_id}/data/csv", status_code=201)
    async def import_project_csv(project_id: RunId, request: Request):
        await asyncio.to_thread(store.project, project_id)
        return await import_csv(request)

    @app.post("/api/data/csv", status_code=201)
    async def import_csv(request: Request):
        if request.headers.get("content-type") != "text/csv":
            return error(415, "BAD_SAMPLE", "Select a UTF-8 CSV file.")
        if not request.headers.get("content-length"):
            return error(411, "BAD_SAMPLE", "Send a bounded CSV file.")
        content = await request.body()

        def ingest():
            metadata = inspect_csv(content)
            name = f"csv-{hashlib.sha256(content).hexdigest()}.csv"
            path = store.workspace / name
            if path.is_symlink():
                raise Conflict("The imported CSV path is already in use.")
            if path.exists():
                with path.open("rb") as previous:
                    if previous.read(CSV_LIMIT + 1) != content:
                        raise Conflict("The imported CSV path is already in use.")
            else:
                atomic_write(path, content)
            return {"file": name, **metadata}

        return await asyncio.to_thread(ingest)

    @app.get("/api/projects/{project_id}/resources")
    def resources(project_id: RunId):
        project = store.workflow(project_id)
        return {
            "mode": "simulation",
            "live_available": False,
            "resources": project["workflow"].get("resources", {}),
        }

    @app.post(
        "/api/projects/{project_id}/runs",
        response_model=RunRecord,
        response_model_exclude_none=False,
        response_model_exclude_unset=True,
        status_code=202,
    )
    def start_run(project_id: RunId, body: RunRequest):
        if body.mode != "simulation":
            return error(422, "DEVICE_UNAVAILABLE", "No approved live adapter is available.", "mode")
        return store.start(project_id, body)

    @app.get(
        "/api/projects/{project_id}/runs",
        response_model=list[RunSummary],
        response_model_exclude_none=False,
        response_model_exclude_unset=True,
    )
    def history(project_id: RunId):
        return store.history(project_id)

    @app.get(
        "/api/runs/{run_id}",
        response_model=RunRecord,
        response_model_exclude_none=False,
        response_model_exclude_unset=True,
    )
    def get_run(run_id: RunId):
        return store.run(run_id)

    @app.post("/api/runs/{run_id}/advance")
    def advance(run_id: RunId, body: AdvanceRequest):
        store.advance(run_id, body.ticket)
        return {"advanced": True}

    @app.post("/api/runs/{run_id}/cancel")
    def stop_run(run_id: RunId):
        return {"state": store.cancel(run_id)}

    @app.get("/api/runs/{run_id}/events")
    async def events(run_id: RunId, request: Request, after: int = 0):
        await asyncio.to_thread(store.run_state, run_id)
        last = request.headers.get("last-event-id", "0")
        cursor = max(0, after, int(last) if last.isascii() and last.isdecimal() and len(last) < 12 else 0)

        async def stream():
            nonlocal cursor
            yield "retry: 1000\n\n"
            next_keepalive = time.monotonic() + 10
            while not await request.is_disconnected():
                items = await asyncio.to_thread(store.events, run_id, cursor)
                for event in items:
                    cursor = event["seq"]
                    yield f"id: {cursor}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
                    if event["type"] == "run_finished":
                        return
                if not items and await asyncio.to_thread(store.run_state, run_id) in TERMINAL:
                    if not await asyncio.to_thread(store.events, run_id, cursor, 1):
                        return
                if time.monotonic() >= next_keepalive:
                    yield ": keepalive\n\n"
                    next_keepalive = time.monotonic() + 10
                await asyncio.sleep(0.1)

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
        )

    @app.get("/api/runs/{run_id}/artifacts/{name}")
    def artifact(run_id: RunId, name: str):
        result = store.run(run_id)
        if name not in ARTIFACTS or "artifacts" not in result:
            raise Missing("Artifact is unavailable.")
        directory = store.artifact_directory(run_id)
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise Missing("Artifact is unavailable.")
        return FileResponse(path, filename=name)

    @app.post("/api/runs/compare")
    def compare_runs(body: CompareRequest):
        runs = [store.run(run_id) for run_id in (body.baseline_id, body.candidate_id)]
        if any(run["state"] not in TERMINAL for run in runs):
            raise Conflict("Wait for both runs to finish.")
        return compare(*runs)

    @app.get("/api/projects/{project_id}/baseline")
    def list_baselines(project_id: RunId):
        return store.current_baselines(project_id)

    @app.post("/api/projects/{project_id}/baseline")
    def approve_baseline(project_id: RunId, body: BaselineRequest):
        if not body.approved:
            raise Conflict("Confirm the baseline explicitly.")
        return store.baseline(project_id, body.run_id, body.note)

    def invoke(provider, operation, action):
        started = time.monotonic()
        selected = None
        outcome = "error"
        metrics = {}
        try:
            if provider == "offline":
                selected = OfflineComposer()
            else:
                with ai_lock:
                    if ai["provider"] is not None or time.monotonic() - ai["last"] < 3:
                        raise Conflict("Wait before sending another provider request.")
                    try:
                        selected = ConfiguredProvider(local=provider == "local")
                    except ImportError as exc:
                        raise ComposerError(
                            "Install the optional AI extra to use a configured provider."
                        ) from exc
                    ai.update(provider=selected, last=time.monotonic())
            result = action(selected)
            outcome = "success"
        finally:
            metrics["elapsed_ms"] = round((time.monotonic() - started) * 1000)
            if isinstance(selected, ConfiguredProvider):
                metrics.update(selected.usage)
                if selected.canceled.is_set():
                    outcome = "canceled"
                with ai_lock:
                    ai["provider"] = None
                selected.close()
            elif provider == "offline":
                metrics["estimated_usd"] = 0.0
            store.record_ai_usage(provider, operation, outcome, metrics)
        return {**result, "metrics": metrics}

    @app.post(
        "/api/ai/draft",
        response_model=Draft,
        response_model_exclude_none=False,
        response_model_exclude_unset=True,
    )
    def draft(body: DraftRequest):
        return invoke(
            body.provider, "draft", lambda provider: proposal(provider, body.prompt, store.workspace)
        )

    @app.post("/api/ai/templates")
    def suggest(body: DraftRequest):
        return invoke(
            "offline",
            "templates",
            lambda provider: {
                "provider": provider.label,
                "templates": [
                    {"id": name, "name": template(name)["name"]} for name in find_templates(body.prompt)
                ],
            },
        )

    @app.post(
        "/api/ai/explain",
        response_model=Explanation,
        response_model_exclude_none=False,
        response_model_exclude_unset=True,
    )
    def explain(body: ExplainRequest):
        run = store.run(body.run_id)
        if run["state"] not in TERMINAL:
            raise Conflict("Wait for the selected run to finish.")
        return invoke(
            body.provider,
            "explain",
            lambda provider: {
                "provider": provider.label,
                "explanation": provider.explain_run(body.question, evidence_for(run)),
            },
        )

    @app.post("/api/ai/cancel")
    def cancel_ai():
        with ai_lock:
            if ai["provider"]:
                ai["provider"].cancel()
        return {"canceled": True}

    return app
