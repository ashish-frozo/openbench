"""Measure a 100-step workspace run and 10,000-sample evidence export."""

import json
import platform
import sqlite3
import tempfile
import time
from pathlib import Path

from openbench.adapters import template
from openbench.api import RunRequest
from openbench.services.reports import generate
from openbench.services.store import Store

with tempfile.TemporaryDirectory(prefix="openbench-benchmark-") as directory:
    root = Path(directory)
    store = Store(root)
    store.acquire()
    try:
        workflow = template("voltage-stability")
        workflow["steps"] = [
            {
                "id": f"measure-{index}",
                "type": "measure",
                "resource": "meter",
                "timeout_ms": 30000,
                "args": {"quantity": "voltage_dc", "count": 1000, "interval_ms": 0},
            }
            for index in range(10)
        ] + [
            {"id": f"note-{index}", "type": "note", "args": {"text": "Bounded synthetic benchmark"}}
            for index in range(90)
        ]
        project = store.create_project(workflow)
        start = time.monotonic()
        queued = store.start(
            project["id"], RunRequest(snapshot_hash=project["hash"], idempotency_key="benchmark")
        )
        store.worker.join()
        run_seconds = time.monotonic() - start
        run = store.run(queued["id"])
        assert run["verdict"] == "PASS" and len(run["samples"]) == 10000
        with sqlite3.connect(store.database) as connection:
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        workspace_bytes = sum(path.stat().st_size for path in root.rglob("*") if path.is_file())
        run.pop("artifacts")
        start = time.monotonic()
        generate(run, root / "export")
        report_seconds = time.monotonic() - start
        print(
            json.dumps(
                {
                    "system": platform.platform(),
                    "python": platform.python_version(),
                    "steps": len(run["steps"]),
                    "samples": len(run["samples"]),
                    "run_seconds": round(run_seconds, 3),
                    "report_seconds": round(report_seconds, 3),
                    "workspace_bytes": workspace_bytes,
                },
                indent=2,
            )
        )
        assert report_seconds < 3 and workspace_bytes < 100_000_000
    finally:
        store.shutdown()
