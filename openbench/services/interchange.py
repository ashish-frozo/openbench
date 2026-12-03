"""Measurement exchange with SQLite and NI TDMS files."""

import csv
import math
import os
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from openbench.adapters import MAX_SAMPLES
from openbench.schema.evidence import RUN_EVIDENCE


def _tdms():
    try:
        import nptdms
    except ImportError as exc:
        raise ValueError("Install the tdms extra with uv sync --extra tdms.") from exc
    return nptdms


def export_measurements(evidence: Path, destination: Path):
    extension = destination.suffix.lower()
    if extension not in {".sqlite", ".db", ".tdms"}:
        raise ValueError("Choose a .sqlite, .db or .tdms output.")
    run = RUN_EVIDENCE.validate_json(evidence.read_bytes())
    if any(not math.isfinite(sample["value"]) for sample in run["samples"]):
        raise ValueError("Measurements must be finite.")
    with TemporaryDirectory(dir=destination.parent) as directory:
        staged = Path(directory) / "measurements"
        if extension == ".tdms":
            tdms = _tdms()
            groups = defaultdict(list)
            for sample in run["samples"]:
                groups[sample["step_id"]].append(sample)
            objects = [
                tdms.RootObject({key: run[key] for key in ("id", "workflow_sha256", "mode", "verdict")})
            ]
            for step_id, samples in groups.items():
                objects.extend(
                    [
                        tdms.GroupObject(step_id),
                        tdms.ChannelObject(
                            step_id,
                            "value",
                            [s["value"] for s in samples],
                            {"unit_string": samples[0]["unit"]},
                        ),
                        tdms.ChannelObject(
                            step_id, "relative_ms", [s["relative_ms"] for s in samples], {"unit_string": "ms"}
                        ),
                        tdms.ChannelObject(step_id, "timestamp", [s["timestamp"] for s in samples]),
                    ]
                )
            with tdms.TdmsWriter(staged) as writer:
                writer.write_segment(objects)
        else:
            with closing(sqlite3.connect(staged)) as db, db:
                db.execute(
                    "CREATE TABLE runs (id TEXT PRIMARY KEY, workflow_sha256 TEXT, mode TEXT, verdict TEXT)"
                )
                db.execute("INSERT INTO runs VALUES (:id, :workflow_sha256, :mode, :verdict)", run)
                db.execute("""CREATE TABLE samples (
                    run_id TEXT, step_id TEXT, sample_index INTEGER, value REAL, unit TEXT,
                    timestamp TEXT, relative_ms INTEGER, synthetic INTEGER, resource TEXT, fixture_hash TEXT)""")
                db.executemany(
                    """INSERT INTO samples VALUES (:run_id, :step_id, :index, :value, :unit,
                    :timestamp, :relative_ms, :synthetic, :resource, :fixture_hash)""",
                    run["samples"],
                )
        os.link(staged, destination)


def import_tdms(source: Path, group: str, channel: str, destination: Path):
    tdms = _tdms()
    with tdms.TdmsFile.open(source) as measurement:
        try:
            series = measurement[group][channel]
        except KeyError as exc:
            raise ValueError(f"Unknown TDMS channel {group}/{channel}.") from exc
        if not 1 <= len(series) <= MAX_SAMPLES or series.dtype.kind not in "iuf":
            raise ValueError(f"Choose a numeric channel containing 1–{MAX_SAMPLES} measurements.")
        values = series[:]
        if not all(math.isfinite(value) for value in values):
            raise ValueError("Measurements must be finite.")
    with TemporaryDirectory(dir=destination.parent) as directory:
        staged = Path(directory) / "measurements.csv"
        with staged.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["value"])
            writer.writerows((value,) for value in values)
        os.link(staged, destination)
