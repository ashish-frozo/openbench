import json
import threading
from pathlib import Path

from typer.testing import CliRunner

from openbench.cli import app
from openbench.services import batch


def test_batch_overlaps_independent_workflows_and_exports_in_input_order(tmp_path, monkeypatch):
    example = Path(__file__).resolve().parents[2] / "examples/voltage-stability/workflow.yaml"
    out = tmp_path / "evidence"
    original = batch.execute
    rendezvous = threading.Barrier(2)

    def synchronized(*args):
        rendezvous.wait(timeout=5)
        return original(*args)

    monkeypatch.setattr(batch, "execute", synchronized)
    result = CliRunner().invoke(
        app, ["batch", str(example), str(example), str(tmp_path / "absent.yaml"), "--out", str(out), "--json"]
    )
    assert result.exit_code == 2, result.exception
    summary = json.loads(result.stdout)
    assert summary == json.loads((out / "batch.json").read_text())
    assert [row["verdict"] for row in summary["runs"]] == ["PASS", "PASS", "ERROR"]
    first, second, invalid = summary["runs"]
    assert first["run_id"] != second["run_id"]
    assert first["workflow_sha256"] == second["workflow_sha256"]
    for row in (first, second):
        assert json.loads((out / row["manifest"]).read_text())["run_id"] == row["run_id"]
    assert "manifest" not in invalid
    before = (out / "batch.json").read_bytes()
    assert CliRunner().invoke(app, ["batch", str(example), "--out", str(out)]).exit_code == 2
    assert (out / "batch.json").read_bytes() == before


def test_cancel_running_and_queued_batch_retains_partial_evidence(tmp_path, monkeypatch):
    example = Path(__file__).resolve().parents[2] / "examples/voltage-stability/workflow.yaml"
    cancel = threading.Event()
    run_engine = batch.execute

    def cancel_on_sample(result, workspace, event):
        def observe(item):
            if item["type"] == "sample":
                cancel.set()

        return run_engine(result, workspace, event, persist=observe)

    monkeypatch.setattr(batch, "execute", cancel_on_sample)
    out = tmp_path / "evidence"
    result = batch.run_batch([example, example], out, 1, 42, None, cancel)
    assert result["verdict"] == "CANCELED"
    active, queued = result["runs"]
    assert active["verdict"] == queued["verdict"] == "CANCELED"
    evidence = json.loads((out / Path(active["manifest"]).parent / "run.json").read_bytes())
    assert len(evidence["samples"]) == 1
    assert "manifest" not in queued
