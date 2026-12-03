"""Transactional workspace history and one local execution worker."""

import json
import logging
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path

from openbench.adapters import DATA
from openbench.engine import execute, prepare, utc_now
from openbench.schema import canonical_json, digest
from openbench.services.reports import generate
from openbench.validation import validate

LOG = logging.getLogger(__name__)
TERMINAL = {"completed", "failed_infrastructure", "canceled"}

DDL = """
CREATE TABLE projects (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL, revision INTEGER NOT NULL
);
CREATE TABLE workflow_versions (
    project_id TEXT NOT NULL REFERENCES projects(id), revision INTEGER NOT NULL,
    hash TEXT NOT NULL, workflow TEXT NOT NULL, PRIMARY KEY(project_id, revision)
);
CREATE TABLE runs (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
    created_at TEXT NOT NULL, state TEXT NOT NULL, request_key TEXT NOT NULL,
    request_hash TEXT NOT NULL, body TEXT NOT NULL, UNIQUE(project_id, request_key)
);
CREATE UNIQUE INDEX active_run ON runs((1)) WHERE state IN ('queued', 'running');
CREATE INDEX run_history ON runs(project_id, created_at DESC);
CREATE TABLE run_events (
    run_id TEXT NOT NULL REFERENCES runs(id), seq INTEGER NOT NULL, body TEXT NOT NULL,
    PRIMARY KEY(run_id, seq)
);
CREATE TABLE step_results (
    run_id TEXT NOT NULL REFERENCES runs(id), step_id TEXT NOT NULL, attempt INTEGER NOT NULL,
    body TEXT NOT NULL, PRIMARY KEY(run_id, step_id, attempt)
);
CREATE TABLE samples (
    run_id TEXT NOT NULL REFERENCES runs(id), step_id TEXT NOT NULL, sample_index INTEGER NOT NULL,
    body TEXT NOT NULL, PRIMARY KEY(run_id, step_id, sample_index)
);
CREATE TABLE baselines (
    id INTEGER PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
    workflow_id TEXT NOT NULL, run_id TEXT NOT NULL REFERENCES runs(id),
    created_at TEXT NOT NULL, note TEXT NOT NULL
);
CREATE TABLE artifacts (
    run_id TEXT NOT NULL REFERENCES runs(id), name TEXT NOT NULL,
    sha256 TEXT NOT NULL, bytes INTEGER NOT NULL, PRIMARY KEY(run_id, name)
);
PRAGMA user_version = 1;
"""


AI_USAGE_MIGRATION = """
CREATE TABLE ai_usage (
    id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, provider TEXT NOT NULL,
    operation TEXT NOT NULL, outcome TEXT NOT NULL, elapsed_ms INTEGER NOT NULL,
    prompt_tokens INTEGER, completion_tokens INTEGER, estimated_usd REAL
);
PRAGMA user_version = 2;
"""


class Conflict(ValueError):
    pass


class Missing(KeyError):
    pass


class StepGate:
    def __init__(self):
        self.lock = threading.Lock()
        self.release = threading.Event()
        self.pending = None
        self.ticket = 0

    def pause(self, step_id, emit, check):
        with self.lock:
            self.ticket += 1
            self.pending = self.ticket
            self.release.clear()
        try:
            emit("debug_paused", {"step_id": step_id, "ticket": self.ticket})
            while not self.release.wait(0.05):
                check()
            check()
        finally:
            with self.lock:
                self.pending = None

    def advance(self, ticket):
        with self.lock:
            if self.pending != ticket:
                raise Conflict("This block is no longer paused.")
            self.pending = None
            self.release.set()


class Store:
    def __init__(self, workspace):
        self.workspace = Path(workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.data = self.workspace / ".openbench"
        self.data.mkdir(exist_ok=True)
        if self.data.is_symlink():
            raise ValueError("Workspace storage cannot be a symlink.")
        self.database = self.data / "workspace.sqlite3"
        if self.database.is_symlink():
            raise ValueError("Workspace database cannot be a symlink.")
        self.lock = threading.RLock()
        self.cancel_event = None
        self.step_gate = None
        self.worker = None
        self.worker_id = None
        with self.connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                connection.executescript("BEGIN IMMEDIATE;\n" + DDL + AI_USAGE_MIGRATION + "\nCOMMIT;")
            elif version == 1:
                connection.executescript("BEGIN IMMEDIATE;\n" + AI_USAGE_MIGRATION + "\nCOMMIT;")
            elif version != 2:
                raise ValueError(f"Unsupported database version {version}.")
        self.guard = None

    def acquire(self):
        path = self.data / "service.sqlite3"
        if path.is_symlink():
            raise ValueError("Workspace service lock cannot be a symlink.")
        guard = sqlite3.connect(path, timeout=0, check_same_thread=False)
        try:
            guard.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:
            guard.close()
            raise Conflict("This workspace is already open in another service.") from exc
        self.guard = guard
        try:
            self.recover()
        except Exception:
            guard.close()
            self.guard = None
            raise

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.database, timeout=10)
        connection.execute("PRAGMA foreign_keys=ON")
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def projects(self):
        with self.connect() as connection:
            return [
                dict(row) for row in connection.execute("SELECT * FROM projects ORDER BY created_at DESC")
            ]

    def project(self, project_id):
        current = self.workflow(project_id)
        metadata = {key: current["workflow"][key] for key in ("schema_version", "description")}
        return {key: current[key] for key in ("id", "name", "created_at", "revision")} | metadata

    def create_project(self, raw, starter=False):
        workflow = validate(raw, workspace=self.workspace)
        project_id = str(uuid.uuid4())
        if starter and workflow.id == "temperature-csv":
            source = (DATA / "temperature.csv").read_bytes()
            path = self.workspace / "temperature.csv"
            try:
                with path.open("xb") as file:
                    file.write(source)
            except FileExistsError:
                path = self.workspace / f"temperature-{project_id}.csv"
                with path.open("xb") as file:
                    file.write(source)
                raw = workflow.model_dump(mode="json", exclude_none=True)
                raw["steps"][0]["args"]["file"] = path.name
                workflow = validate(raw, workspace=self.workspace)
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO projects VALUES (?, ?, ?, 1)", (project_id, workflow.name, utc_now())
            )
            self.write_version(connection, project_id, 1, workflow)
        return self.workflow(project_id)

    def write_version(self, connection, project_id, revision, workflow):
        raw = workflow.model_dump(mode="json", exclude_none=True)
        connection.execute(
            "INSERT INTO workflow_versions VALUES (?, ?, ?, ?)",
            (project_id, revision, digest(raw), canonical_json(raw)),
        )

    def workflow(self, project_id):
        with self.connect() as connection:
            row = connection.execute(
                """SELECT p.*, v.hash, v.workflow FROM projects p JOIN workflow_versions v
                   ON v.project_id=p.id AND v.revision=p.revision WHERE p.id=?""",
                (project_id,),
            ).fetchone()
        if row is None:
            raise Missing("Project not found.")
        return {**dict(row), "workflow": json.loads(row["workflow"])}

    def save(self, project_id, revision, raw):
        workflow = validate(raw, workspace=self.workspace)
        with self.connect() as connection:
            changed = connection.execute(
                "UPDATE projects SET revision=revision+1, name=? WHERE id=? AND revision=?",
                (workflow.name, project_id, revision),
            )
            if changed.rowcount != 1:
                raise Conflict("The saved revision changed. Reload before saving.")
            self.write_version(connection, project_id, revision + 1, workflow)
        return self.workflow(project_id)

    def start(self, project_id, request):
        payload = request.model_dump(exclude={"idempotency_key"})
        if not request.debug:
            payload.pop("debug", None)
        key = request.idempotency_key
        with self.lock, self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            prior = connection.execute(
                "SELECT id, request_hash FROM runs WHERE project_id=? AND request_key=?",
                (project_id, key),
            ).fetchone()
            request_hash = digest(payload)
            if prior:
                if prior["request_hash"] != request_hash:
                    raise Conflict("The idempotency key was already used with different settings.")
                return self.run(prior["id"])
            if connection.execute("SELECT 1 FROM runs WHERE state IN ('queued','running')").fetchone():
                raise Conflict("A run is already active in this workspace.")
            current = self.workflow(project_id)
            if current["hash"] != request.snapshot_hash:
                raise Conflict("Save and reload the requested workflow revision before running.")
            result = prepare(
                current["workflow"], self.workspace, request.parameters, request.seed, request.source_revision
            )
            result["project_id"] = project_id
            connection.execute(
                "INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    result["id"],
                    project_id,
                    result["created_at"],
                    result["state"],
                    key,
                    request_hash,
                    canonical_json(result),
                ),
            )
            connection.executemany(
                "INSERT INTO run_events VALUES (?, ?, ?)",
                [(result["id"], event["seq"], canonical_json(event)) for event in result["events"]],
            )
            connection.commit()
            self.worker_id = result["id"]
            self.cancel_event = threading.Event()
            self.step_gate = StepGate() if request.debug else None
            self.worker = threading.Thread(
                target=self.work, args=(result, self.cancel_event, self.step_gate), daemon=True
            )
            response = json.loads(canonical_json(result))
            self.worker.start()
            return response

    def store_event(self, event):
        if event["type"] == "run_finished":
            return
        run_id = event["run_id"]
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO run_events VALUES (?, ?, ?)", (run_id, event["seq"], canonical_json(event))
            )
            payload = event["payload"]
            if event["type"] == "sample":
                connection.execute(
                    "INSERT INTO samples VALUES (?, ?, ?, ?)",
                    (run_id, payload["step_id"], payload["index"], canonical_json(payload)),
                )
            elif event["type"] == "step_finished":
                connection.execute(
                    "INSERT INTO step_results VALUES (?, ?, ?, ?)",
                    (run_id, payload["step_id"], payload["attempt"], canonical_json(payload)),
                )
            elif event["type"] == "run_started":
                connection.execute("UPDATE runs SET state='running' WHERE id=?", (run_id,))

    def advance(self, run_id, ticket):
        with self.lock:
            if self.worker_id != run_id or not self.step_gate:
                raise Conflict("There is no active debugger for this run.")
            self.step_gate.advance(ticket)

    def work(self, result, cancel, gate=None):
        execute(result, self.workspace, cancel, self.store_event, before_step=gate.pause if gate else None)
        self.finish(result)

    def finish(self, result):
        self.append_terminal_event(result)
        manifest = {}
        try:
            manifest = generate(result, self.artifact_directory(result["id"]))
        except (OSError, ValueError):
            LOG.exception("Could not export run %s", result["id"])
            result.update(
                state="failed_infrastructure",
                verdict="ERROR",
                reason_code="EXPORT_ERROR",
                message="Evidence export failed. Check workspace free space and permissions.",
            )
            result["events"].pop()
            self.append_terminal_event(result)
        if manifest:
            result["artifacts"] = manifest["artifacts"]
        with self.connect() as connection:
            terminal = result["events"][-1]
            connection.execute(
                "INSERT INTO run_events VALUES (?, ?, ?)",
                (result["id"], terminal["seq"], canonical_json(terminal)),
            )
            connection.execute(
                "UPDATE runs SET state=?, body=? WHERE id=?",
                (result["state"], canonical_json(result), result["id"]),
            )
            for name, details in manifest.get("artifacts", {}).items():
                connection.execute(
                    "INSERT INTO artifacts VALUES (?, ?, ?, ?)",
                    (result["id"], name, details["sha256"], details["bytes"]),
                )

    def artifact_directory(self, run_id):
        path = self.data / "runs" / run_id
        if path.resolve() != path:
            raise ValueError("Artifact storage must remain in the selected workspace.")
        return path

    def append_terminal_event(self, result):
        if result["events"] and result["events"][-1]["type"] == "run_finished":
            return
        result["events"].append(
            {
                "seq": len(result["events"]) + 1,
                "run_id": result["id"],
                "timestamp": utc_now(),
                "relative_ms": result.get("duration_ms", 0),
                "type": "run_finished",
                "payload": {key: result[key] for key in ("state", "verdict", "reason_code")},
            }
        )

    def events(self, run_id, after=0, limit=500):
        with self.connect() as connection:
            return [
                json.loads(row["body"])
                for row in connection.execute(
                    "SELECT body FROM run_events WHERE run_id=? AND seq>? ORDER BY seq LIMIT ?",
                    (run_id, after, limit),
                )
            ]

    def run(self, run_id):
        with self.connect() as connection:
            row = connection.execute("SELECT state, body FROM runs WHERE id=?", (run_id,)).fetchone()
            if row is None:
                raise Missing("Run not found.")
            result = json.loads(row["body"])
            result["state"] = row["state"]
            if row["state"] not in TERMINAL:
                for table, key in (("step_results", "steps"), ("samples", "samples")):
                    result[key] = [
                        json.loads(entry["body"])
                        for entry in connection.execute(
                            f"SELECT body FROM {table} WHERE run_id=? ORDER BY rowid",
                            (run_id,),
                        )
                    ]
                result["events"] = [
                    json.loads(entry["body"])
                    for entry in connection.execute(
                        "SELECT body FROM run_events WHERE run_id=? ORDER BY seq",
                        (run_id,),
                    )
                ]
            return result

    def run_state(self, run_id):
        with self.connect() as connection:
            row = connection.execute("SELECT state FROM runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            raise Missing("Run not found.")
        return row["state"]

    def history(self, project_id):
        self.project(project_id)
        with self.connect() as connection:
            rows = connection.execute(
                """SELECT id, state, created_at,
                     json_extract(body,'$.verdict') verdict,
                     json_extract(body,'$.mode') mode,
                     json_extract(body,'$.duration_ms') duration_ms,
                     json_extract(body,'$.workflow_sha256') workflow_sha256
                   FROM runs WHERE project_id=? ORDER BY created_at DESC, rowid DESC""",
                (project_id,),
            )
            return [dict(row) for row in rows]

    def cancel(self, run_id):
        with self.lock:
            current = self.run(run_id)
            if current["state"] not in TERMINAL and run_id == self.worker_id:
                self.cancel_event.set()
            return current["state"]

    def baseline(self, project_id, run_id, note):
        result = self.run(run_id)
        if result["project_id"] != project_id or result["state"] != "completed":
            raise Conflict("Choose a completed simulation from this project.")
        with self.connect() as connection:
            record = (project_id, result["workflow"]["id"], run_id, utc_now(), note)
            connection.execute(
                "INSERT INTO baselines(project_id, workflow_id, run_id, created_at, note) VALUES (?, ?, ?, ?, ?)",
                record,
            )
        return {"project_id": project_id, "run_id": run_id, "note": note, "approved_at": record[3]}

    def current_baselines(self, project_id):
        self.project(project_id)
        query = """SELECT b.* FROM baselines b WHERE b.project_id=?
                   AND b.id=(SELECT max(id) FROM baselines WHERE project_id=b.project_id
                             AND workflow_id=b.workflow_id) ORDER BY b.id DESC"""
        with self.connect() as connection:
            return [dict(row) for row in connection.execute(query, (project_id,))]

    def record_ai_usage(self, provider, operation, outcome, metrics):
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO ai_usage(created_at, provider, operation, outcome, elapsed_ms,
                   prompt_tokens, completion_tokens, estimated_usd) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    utc_now(),
                    provider,
                    operation,
                    outcome,
                    metrics["elapsed_ms"],
                    metrics.get("prompt_tokens"),
                    metrics.get("completion_tokens"),
                    metrics.get("estimated_usd"),
                ),
            )

    def backup(self, destination):
        with self.connect() as connection, sqlite3.connect(destination) as target:
            connection.backup(target)

    def recover(self):
        with self.connect() as connection:
            pending = list(connection.execute("SELECT id FROM runs WHERE state IN ('queued','running')"))
        for row in pending:
            result = self.run(row["id"])
            result.update(
                state="failed_infrastructure",
                verdict="ERROR",
                reason_code="INTERRUPTED",
                message="The local service stopped before the run finished.",
                finished_at=utc_now(),
            )
            self.finish(result)

    def shutdown(self):
        with self.lock:
            if self.worker and self.worker.is_alive():
                self.cancel_event.set()
                self.worker.join()
            if self.guard is not None:
                self.guard.close()
                self.guard = None

    def yaml_export(self, project_id, dump):
        current = self.workflow(project_id)
        return dump(validate(current["workflow"], workspace=self.workspace))
