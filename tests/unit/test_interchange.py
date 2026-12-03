import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from typer.testing import CliRunner

from openbench.cli import app


@pytest.fixture()
def evidence(tmp_path):
    workflow = Path(__file__).resolve().parents[2] / "examples/voltage-stability/workflow.yaml"
    result = CliRunner().invoke(app, ["run", str(workflow), "--out", str(tmp_path)])
    assert result.exit_code == 0, result.exception
    return tmp_path / "run.json"


def test_sqlite_export_preserves_measurements(evidence, tmp_path):
    db_file = tmp_path / "results.sqlite"
    args = ["export-measurements", str(evidence), str(db_file)]
    assert CliRunner().invoke(app, args).exit_code == 0
    assert CliRunner().invoke(app, args).exit_code == 2
    run = json.loads(evidence.read_bytes())
    with closing(sqlite3.connect(db_file)) as db:
        assert db.execute("SELECT id, mode, verdict FROM runs").fetchall() == [
            (run["id"], "simulation", "PASS")
        ]
        assert db.execute("SELECT value, unit, timestamp FROM samples ORDER BY rowid").fetchall() == [
            (s["value"], s["unit"], s["timestamp"]) for s in run["samples"]
        ]


def test_tdms_round_trip(evidence, tmp_path):
    tdms = pytest.importorskip("nptdms")
    recording = tmp_path / "recording.tdms"
    assert CliRunner().invoke(app, ["export-measurements", str(evidence), str(recording)]).exit_code == 0
    with tdms.TdmsFile.open(recording) as data:
        assert data["readings"]["value"].properties["unit_string"] == "V"
        assert data.properties["mode"] == "simulation"
    csv_path = tmp_path / "readings.csv"
    args = ["import-tdms", str(recording), "readings", "timestamp", str(csv_path)]
    assert CliRunner().invoke(app, args).exit_code == 2
    assert not csv_path.exists()
    args[3] = "value"
    assert CliRunner().invoke(app, args).exit_code == 0
    assert CliRunner().invoke(app, args).exit_code == 2
    with csv_path.open() as stream:
        values = [float(row["value"]) for row in csv.DictReader(stream)]
    assert values == [s["value"] for s in json.loads(evidence.read_bytes())["samples"]]
