import csv
import hashlib
import io
import json
import sqlite3
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from openbench.adapters import template
from openbench.api import create_app
from openbench.engine import snapshot
from openbench.schema import canonical_json
from openbench.schema.evidence import RUN_EVIDENCE
from openbench.services.store import Store
from openbench.validation import validate

BASE = "http://127.0.0.1:8765"
HEADERS = {"origin": BASE, "x-openbench": "workspace"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path), base_url=BASE, headers=HEADERS) as local:
        local.get("/")
        yield local


def create(client, raw=None):
    response = client.post(
        "/api/projects", json={"workflow": raw} if raw else {"template": "voltage-stability"}
    )
    assert response.status_code == 201, response.text
    return response.json()


def request(project, key="first", **options):
    return {"snapshot_hash": project["hash"], "idempotency_key": key, **options}


def begin(client, project, **options):
    response = client.post(f"/api/projects/{project['id']}/runs", json=request(project, **options))
    assert response.status_code == 202, response.text
    return response.json()


def completed(client, run_id):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        run = client.get(f"/api/runs/{run_id}").json()
        if run["verdict"]:
            return run
        time.sleep(0.02)
    pytest.fail("Run did not finish")


@pytest.mark.parametrize(
    ("name", "verdict", "code", "mean"),
    [
        ("voltage-normal-v1", "PASS", None, 3.30),
        ("voltage-low-v1", "FAIL", "OUT_OF_RANGE", 3.11),
        ("voltage-timeout-v1", "ERROR", "READ_TIMEOUT", None),
        ("voltage-bad-v1", "ERROR", "BAD_SAMPLE", None),
    ],
)
def test_execution_exports_and_event_replay(client, name, verdict, code, mean):
    raw = template("voltage-stability")
    raw["resources"]["meter"]["fixture"] = name
    raw["steps"][0]["timeout_ms"] = 80 if code == "READ_TIMEOUT" else 900
    project = create(client, raw)
    run = completed(client, begin(client, project)["id"])
    assert run["verdict"] == verdict and run["reason_code"] == code
    if mean is not None:
        assert run["steps"][1]["output"] == mean
    start = f"/api/runs/{run['id']}"
    stream = client.get(f"{start}/events", headers={"last-event-id": "2"}).text
    replayed = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
    assert replayed == run["events"][2:]
    manifest = client.get(f"{start}/artifacts/manifest.json").json()["artifacts"]
    assert "report.docx" in manifest
    for name, info in manifest.items():
        data = client.get(f"{start}/artifacts/{name}").content
        assert hashlib.sha256(data).hexdigest() == info["sha256"]
        if name == "run.json":
            RUN_EVIDENCE.validate_json(data)
            evidence = json.loads(data)
            for key in ("steps", "samples", "events", "verdict", "workflow_sha256", "reproduction_command"):
                assert evidence[key] == run[key]
        if name == "samples.csv":
            rows = list(csv.DictReader(data.decode().splitlines()))
            assert [float(row["value"]) for row in rows] == [item["value"] for item in run["samples"]]
        if name == "report.docx":
            with ZipFile(io.BytesIO(data)) as package:
                document = ET.fromstring(package.read("word/document.xml"))
                content = " ".join(document.itertext())
                assert run["id"] in content and verdict in content and run["mode_label"] in content
                assert all(step["step_id"] in content for step in run["steps"])
        if name == "report.html":
            assert verdict.encode() in data and b"synthetic readings" in data
        if name == "junit.xml":
            root = ET.fromstring(data)
            assert int(root.get("failures")) == (verdict == "FAIL")
            assert int(root.get("errors")) == (verdict == "ERROR")


def test_single_run_idempotency_and_immutable_revision(client):
    raw = template("voltage-stability")
    raw["steps"][0]["args"]["interval_ms"] = 300
    project = create(client, raw)
    run = begin(client, project)
    path = f"/api/projects/{project['id']}"
    assert begin(client, project)["id"] == run["id"]
    assert client.post(f"{path}/runs", json=request(project, "different")).status_code == 409
    assert client.post(f"{path}/runs", json=request(project, seed=17)).status_code == 409
    raw["parameters"]["min_v"]["default"] = 3.35
    body = {"expected_revision": 1, "workflow": raw}
    assert client.put(f"{path}/workflow", json=body).status_code == 200
    assert client.put(f"{path}/workflow", json=body).status_code == 409
    result = completed(client, run["id"])
    assert result["workflow_sha256"] == project["hash"]
    assert result["verdict"] == "PASS"
    assert result["steps"][2]["limit"]["lower"] == 3.2


@pytest.mark.parametrize("during_wait", [False, True])
def test_cancel_retains_partial_evidence(client, during_wait):
    raw = template("voltage-stability")
    if during_wait:
        raw["steps"].insert(
            0, {"id": "pause", "type": "wait", "timeout_ms": 8000, "args": {"duration_ms": 7000}}
        )
    else:
        raw["steps"][0]["args"]["interval_ms"] = 300
    project = create(client, raw)
    run = begin(client, project)
    run_url = f"/api/runs/{run['id']}"
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        current = client.get(run_url).json()
        if any(item["type"] == ("step_started" if during_wait else "sample") for item in current["events"]):
            break
        time.sleep(0.01)
    else:
        pytest.fail("Run did not reach the cancellation point")
    start = time.monotonic()
    assert client.post(run_url + "/cancel", json={}).is_success
    result = completed(client, run["id"])
    assert time.monotonic() - start < 0.6
    assert result["verdict"] == "CANCELED"
    if not during_wait:
        assert 0 < len(result["samples"]) < 5
    assert client.get(run_url + "/artifacts/run.json").is_success


def test_recovery_and_backup(tmp_path):
    store = Store(tmp_path)
    project = store.create_project(template("voltage-stability"))
    result = snapshot(validate(project["workflow"]), {}, 42)
    result["project_id"] = project["id"]
    with store.connect() as connection:
        connection.execute(
            "INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                result["id"],
                project["id"],
                result["created_at"],
                "running",
                "recovery",
                "hash",
                canonical_json(result),
            ),
        )
    recovered = Store(tmp_path)
    recovered.acquire()
    finished = recovered.run(result["id"])
    assert finished["verdict"] == "ERROR" and finished["reason_code"] == "INTERRUPTED"
    assert finished["events"][-1]["type"] == "run_finished"
    assert (recovered.artifact_directory(result["id"]) / "report.html").is_file()
    backup = tmp_path / "backup.sqlite3"
    recovered.backup(backup)
    with sqlite3.connect(backup) as connection:
        assert connection.execute("SELECT count(*) FROM runs").fetchone() == (1,)
    recovered.shutdown()


def test_loopback_auth_live_and_import_boundaries(client):
    assert client.get("/", headers={"host": "external.example:8765"}).status_code == 403
    assert client.get("/api/templates", headers={"origin": "https://external.example"}).status_code == 403
    assert client.post("/api/projects", json={}, headers={"x-openbench": ""}).status_code == 403
    assert client.post("/api/projects/import", json={"yaml": "X" * 180000}).status_code == 413
    assert client.post("/api/projects/import", json={"yaml": "{wrong:"}).status_code == 422
    raw = template("temperature-csv")
    raw["steps"][0]["args"]["file"] = "../temperature.csv"
    assert client.post("/api/projects", json={"workflow": raw}).status_code == 422
    project = create(client)
    response = client.post(f"/api/projects/{project['id']}/runs", json=request(project, mode="live"))
    assert response.json()["error"]["code"] == "DEVICE_UNAVAILABLE"
    client.cookies.clear()
    assert client.get("/api/templates").status_code == 401


def test_compare_explicit_baseline_and_cli_parity(client, tmp_path):
    project = create(client)
    baseline = completed(client, begin(client, project)["id"])
    candidate = completed(client, begin(client, project, key="same")["id"])
    response = client.post(
        "/api/runs/compare", json={"baseline_id": baseline["id"], "candidate_id": candidate["id"]}
    )
    assert response.json()["comparable"]
    assert next(row for row in response.json()["steps"] if row["step_id"] == "mean")["absolute_delta"] == 0
    path = f"/api/projects/{project['id']}"
    assert (
        client.post(
            f"{path}/baseline", json={"run_id": baseline["id"], "note": "Reference", "approved": False}
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"{path}/baseline", json={"run_id": baseline["id"], "note": "Reference", "approved": True}
        ).json()["note"]
        == "Reference"
    )
    changed = template("voltage-stability")
    changed["resources"]["meter"]["fixture"] = "voltage-low-v1"
    other = completed(client, begin(client, create(client, changed))["id"])
    comparison = client.post(
        "/api/runs/compare", json={"baseline_id": baseline["id"], "candidate_id": other["id"]}
    ).json()
    assert not comparison["comparable"]
    assert "Fixture profile" in {difference["field"] for difference in comparison["changes"]}
    yaml_file = tmp_path / "workflow.yaml"
    yaml_file.write_bytes(client.get(f"{path}/workflow.yaml").content)
    cli = Path(sys.executable).with_name("openbench.exe" if sys.platform == "win32" else "openbench")
    output = tmp_path / "cli"
    command = subprocess.run(
        [str(cli), "run", str(yaml_file), "--seed", "42", "--out", str(output), "--json"],
        capture_output=True,
        text=True,
        timeout=6,
    )
    assert command.returncode == 0, command.stderr
    exported = json.loads((output / "run.json").read_bytes())
    assert exported["verdict"] == baseline["verdict"]
    assert exported["workflow_sha256"] == baseline["workflow_sha256"]
    assert [sample["value"] for sample in exported["samples"]] == [
        sample["value"] for sample in baseline["samples"]
    ]
    assert exported["steps"][2]["limit"] == baseline["steps"][2]["limit"]
    assert "--seed 42" in exported["reproduction_command"]


def test_service_lease_prevents_second_owner(tmp_path):
    from openbench.services.store import Conflict

    first, second = Store(tmp_path), Store(tmp_path)
    first.acquire()
    try:
        with pytest.raises(Conflict, match="already open"):
            second.acquire()
    finally:
        first.shutdown()
    second.acquire()
    second.shutdown()


def test_parallel_run_requests_are_serialized(client):
    from concurrent.futures import ThreadPoolExecutor

    workflow = template("voltage-stability")
    workflow["steps"][0]["args"]["interval_ms"] = 350
    project = create(client, workflow)
    path = f"/api/projects/{project['id']}/runs"

    def start(key):
        return client.post(path, json=request(project, key))

    with ThreadPoolExecutor(max_workers=2) as executor:
        first, second = list(executor.map(start, ["one", "two"]))
    assert sorted((first.status_code, second.status_code)) == [202, 409]
    run_id = (first if first.status_code == 202 else second).json()["id"]
    completed(client, run_id)


def test_temperature_starter_preserves_existing_csv(client, tmp_path):
    path = tmp_path / "temperature.csv"
    path.write_text("temperature\n105\n", encoding="utf-8")
    project = client.post("/api/projects", json={"template": "temperature-csv"}).json()
    assert project["workflow"]["steps"][0]["args"]["file"] != path.name
    run = completed(client, begin(client, project)["id"])
    assert run["verdict"] == "PASS" and all(row["synthetic"] for row in run["samples"])
    assert path.read_text(encoding="utf-8") == "temperature\n105\n"


@pytest.mark.skipif(sys.platform == "win32", reason="The CLI signal smoke uses POSIX SIGINT.")
def test_cli_exit_codes_and_cancellation(tmp_path):
    import signal

    from openbench.schema import dump_yaml

    cli = str(Path(sys.executable).with_name("openbench"))
    workflow_file = tmp_path / "workflow.yaml"
    raw = template("voltage-stability")
    raw["steps"][0]["args"]["interval_ms"] = 0
    for fixture, expected in (("voltage-normal-v1", 0), ("voltage-low-v1", 1), ("voltage-bad-v1", 2)):
        raw["resources"]["meter"]["fixture"] = fixture
        workflow_file.write_text(dump_yaml(validate(raw)), encoding="utf-8")
        output = tmp_path / fixture
        result = subprocess.run(
            [cli, "run", str(workflow_file), "--out", str(output), "--json"],
            capture_output=True,
            text=True,
            timeout=6,
        )
        assert result.returncode == expected
        assert json.loads(result.stdout)["verdict"] == ("PASS", "FAIL", "ERROR")[expected]
    raw["resources"]["meter"]["fixture"] = "voltage-normal-v1"
    raw["steps"][0]["args"]["interval_ms"] = 1000
    raw["steps"][0]["timeout_ms"] = 8000
    workflow_file.write_text(dump_yaml(validate(raw)), encoding="utf-8")
    output = tmp_path / "cancel"
    with subprocess.Popen(
        [cli, "run", str(workflow_file), "--out", str(output), "--json"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as process:
        try:
            deadline = time.monotonic() + 5
            while not (output / ".openbench-export").exists() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert (output / ".openbench-export").exists()
            time.sleep(0.1)
            process.send_signal(signal.SIGINT)
            stdout, stderr = process.communicate(timeout=5)
            assert process.returncode == 3, stderr
            assert json.loads(stdout)["verdict"] == "CANCELED"
            saved = json.loads((output / "run.json").read_bytes())
            assert 0 < len(saved["samples"]) < 5
        finally:
            if process.poll() is None:
                process.kill()


def test_service_process_interruption_preserves_observed_samples(tmp_path):
    import socket
    from contextlib import contextmanager

    import httpx

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    cli = Path(sys.executable).with_name("openbench.exe" if sys.platform == "win32" else "openbench")

    @contextmanager
    def serve():
        with (
            subprocess.Popen(
                [str(cli), "serve", "--workspace", str(tmp_path), "--port", str(port)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ) as proc,
            httpx.Client(base_url=origin, headers={"origin": origin, "x-openbench": "workspace"}) as browser,
        ):
            try:
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    try:
                        assert browser.get("/api/health").is_success
                        break
                    except httpx.ConnectError:
                        time.sleep(0.03)
                else:
                    pytest.fail("Service did not come up")
                browser.get("/")
                yield proc, browser
            finally:
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(timeout=10)

    with serve() as (proc, browser):
        raw = template("voltage-stability")
        raw["steps"][0]["args"]["interval_ms"] = 2000
        raw["steps"][0]["timeout_ms"] = 12000
        project = create(browser, raw)
        queued = begin(browser, project)
        url = f"/api/runs/{queued['id']}"
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            observed = browser.get(url).json()
            if observed["samples"]:
                break
            time.sleep(0.03)
        else:
            pytest.fail("Service produced no reading before interruption")
        proc.kill()
        proc.wait(timeout=5)
    with serve() as (_, browser):
        recovered = browser.get(url).json()
        assert recovered["reason_code"] == "INTERRUPTED"
        assert recovered["verdict"] == "ERROR"
        assert recovered["samples"] == observed["samples"]
        assert browser.get(url + "/artifacts/run.json").is_success
        assert len(browser.get(f"/api/projects/{project['id']}/runs").json()) == 1


def test_csv_picker_validates_and_stores_a_workspace_copy(client, tmp_path):
    project = create(client)
    path = f"/api/projects/{project['id']}/data/csv"
    data = b"label,temperature,partial\nroom,21.2,1\nhall,22.3,invalid\n"
    first = client.post(path, content=data, headers={"content-type": "text/csv"})
    assert first.status_code == 201, first.text
    result = first.json()
    assert result["numeric_columns"] == ["temperature"]
    assert result["preview"] == [["room", "21.2", "1"], ["hall", "22.3", "invalid"]]
    assert (tmp_path / result["file"]).read_bytes() == data
    assert client.post(path, content=data, headers={"content-type": "text/csv"}).json() == result
    assert client.post(path, content=b"a,b\n1\n", headers={"content-type": "text/csv"}).status_code == 422
    assert client.post(path, content=b"x" * 1000001, headers={"content-type": "text/csv"}).status_code == 413
    assert client.post(path, content=data, headers={"content-type": "application/json"}).status_code == 415


def test_debug_advance_is_one_block_and_cancel_preserves_outputs(client):
    project = create(client)
    run = begin(client, project, debug=True)
    path = f"/api/runs/{run['id']}"

    def paused(ticket):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            current = client.get(path).json()
            if any(
                event["type"] == "debug_paused" and event["payload"]["ticket"] == ticket
                for event in current["events"]
            ):
                return current
            time.sleep(0.01)
        pytest.fail("Debugger did not pause at the expected block")

    assert paused(1)["steps"] == []
    assert client.post(path + "/advance", json={"ticket": 1}).is_success
    assert client.post(path + "/advance", json={"ticket": 1}).status_code == 409
    first = paused(2)
    assert [step["step_id"] for step in first["steps"]] == ["readings"]
    assert len(first["samples"]) == 5
    assert client.post(path + "/advance", json={"ticket": 2}).is_success
    assert paused(3)["steps"][1]["output"] == 3.3
    assert client.post(path + "/cancel", json={}).is_success
    stopped = completed(client, run["id"])
    assert stopped["verdict"] == "CANCELED"
    assert len(stopped["steps"]) == 2
    assert client.post(path + "/advance", json={"ticket": 3}).status_code == 409
