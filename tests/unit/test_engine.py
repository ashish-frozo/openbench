import copy
import io
import threading
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

import pytest

from openbench.adapters import DATA, SimulatedMeter, template
from openbench.engine import execute, snapshot
from openbench.services.compare import compare
from openbench.services.reports import csv_cell, generate, html_report, word_report
from openbench.validation import validate


class Clock:
    def __init__(self):
        self.seconds = 0

    def monotonic(self):
        return self.seconds

    def wait(self, seconds):
        self.seconds += seconds


def evaluate(raw, path, *, clock=None, emit=None, cancel=None):
    return execute(snapshot(validate(raw), {}, 42), path, cancel, emit, clock)


def test_fake_clock_and_meter_cleanup(tmp_path, monkeypatch):
    clock = Clock()
    cancel = threading.Event()
    closed = []
    close = SimulatedMeter.close

    def close_and_record(meter):
        close(meter)
        closed.append(meter.opened)

    def stop_after_two(event):
        if event["type"] == "sample" and event["payload"]["index"] == 1:
            cancel.set()

    monkeypatch.setattr(SimulatedMeter, "close", close_and_record)
    result = evaluate(
        template("voltage-stability"), tmp_path, clock=clock, cancel=cancel, emit=stop_after_two
    )
    assert result["duration_ms"] == 100
    assert result["verdict"] == "CANCELED"
    assert result["steps"][0]["status"] == "CANCELED"
    assert [sample["relative_ms"] for sample in result["samples"]] == [0, 100]
    assert closed == [False]


def test_nonfinite_fixture_is_an_invalid_sample(tmp_path, monkeypatch):
    from openbench import engine

    load = engine.fixture

    def bad_fixture(name):
        fixture = copy.deepcopy(load(name))
        fixture["values"][0] = float("nan")
        return fixture

    monkeypatch.setattr(engine, "fixture", bad_fixture)
    run = evaluate(template("voltage-stability"), tmp_path, clock=Clock())
    assert run["verdict"] == "ERROR" and run["reason_code"] == "BAD_SAMPLE"
    assert not run["samples"]


@pytest.mark.parametrize("template_id", ["voltage-stability", "temperature-csv", "repeated-resistance"])
def test_starter_templates_are_seed_deterministic(tmp_path, template_id):
    (tmp_path / "temperature.csv").write_bytes((DATA / "temperature.csv").read_bytes())
    first, second = [evaluate(template(template_id), tmp_path, clock=Clock()) for _ in range(2)]
    assert first["id"] != second["id"]
    assert first["workflow_sha256"] == second["workflow_sha256"]
    assert first["verdict"] == second["verdict"] == "PASS"
    assert [row["value"] for row in first["samples"]] == [row["value"] for row in second["samples"]]


def test_csv_sources_are_recorded_as_supplied_data(tmp_path):
    file = tmp_path / "temperature.csv"
    file.write_text("temperature\n20\n21\n22\n", encoding="utf-8")
    raw = template("temperature-csv")
    run = evaluate(raw, tmp_path, clock=Clock())
    assert not any(row["synthetic"] for row in run["samples"])
    assert {row["fixture_hash"] for row in run["samples"]} == {run["csv_hashes"]["readings"]}
    assert "CSV replay · temperature.csv · temperature · 3 readings" in html_report(run)
    raw["steps"][0]["args"]["source_name"] = "bench & chamber.csv"
    named = evaluate(raw, tmp_path, clock=Clock())
    assert compare(run, named)["comparable"]
    assert "CSV replay · bench &amp; chamber.csv · temperature · 3 readings" in html_report(named)
    with ZipFile(io.BytesIO(word_report(named))) as archive:
        paragraphs = ET.fromstring(archive.read("word/document.xml")).itertext()
        assert "CSV replay · bench & chamber.csv · temperature · 3 readings" in paragraphs
    file.write_text("temperature\n20\nNaN\n", encoding="utf-8")
    broken = evaluate(raw, tmp_path)
    assert broken["reason_code"] == "BAD_SAMPLE" and len(broken["samples"]) == 1


def test_100_steps_and_output_safety(tmp_path):
    raw = template("voltage-stability")
    raw["name"] = "<script>alert(1)</script>"
    raw["steps"][0]["args"]["interval_ms"] = 0
    raw["steps"].extend(
        {"id": f"step-{index}", "type": "note", "args": {"text": "<img src=x onerror=alert(1)>"}}
        for index in range(95)
    )
    run = evaluate(raw, tmp_path, clock=Clock())
    generate(run, tmp_path)
    assert len(run["steps"]) == 100
    assert run["verdict"] == "PASS"
    report = Path(tmp_path, "report.html").read_text()
    assert "&lt;script&gt;" in report and "<script>" not in report
    assert "&lt;img" in report and "<img src=" not in report
    assert csv_cell("  =SUM(A1:A2)").startswith("'")
    assert csv_cell(-10) == -10


def test_statistics_annotation_wait_and_disabled_steps(tmp_path):
    raw = template("voltage-stability")
    raw["steps"][0]["args"]["interval_ms"] = 0
    raw["steps"][2]["args"]["inclusive"] = False
    raw["parameters"]["min_v"]["default"] = 3.3
    raw["steps"].extend(
        [
            {
                "id": "mark",
                "type": "annotate",
                "args": {"source": {"ref": "mean.value"}, "label": "Observed mean"},
            },
            {"id": "pause", "type": "wait", "args": {"duration_ms": 25}},
            {"id": "disabled", "type": "note", "enabled": False, "args": {"text": "Skip this"}},
        ]
    )
    run = evaluate(raw, tmp_path, clock=Clock())
    assert run["verdict"] == "FAIL"
    assert run["steps"][-3]["output"]["source"] == "mean.value"
    assert run["steps"][-2]["duration_ms"] == 25
    assert run["steps"][-1]["status"] == "SKIPPED"
    for operation, expected in (
        ("min", 3.28),
        ("max", 3.32),
        ("median", 3.30),
        ("stddev", 0.01414213562373095),
    ):
        raw["steps"][1]["args"]["operation"] = operation
        assert evaluate(raw, tmp_path, clock=Clock())["steps"][1]["output"] == pytest.approx(expected)


def test_debugger_expires_at_original_run_deadline(tmp_path):
    from openbench.services.store import StepGate

    gate = StepGate()
    clock = Clock()
    result = snapshot(validate(template("voltage-stability")), {}, 42)

    def reach_deadline(event):
        if event["type"] == "debug_paused":
            clock.wait(120)

    execute(result, tmp_path, persist=reach_deadline, clock=clock, before_step=gate.pause)
    assert result["reason_code"] == "READ_TIMEOUT"
    assert result["duration_ms"] == 120000
    assert result["steps"] == [] and gate.pending is None


@pytest.mark.parametrize(
    ("operation", "samples", "expected"),
    [
        ("fft_peak_amplitude", [0, 3, 0, -3], 3),
        ("fft_peak_amplitude", [2, -2, 2, -2], 2),
        ("fft_peak_amplitude", [1, 0, -1], 4 / 3),
        ("fft_peak_amplitude", [-5], 5),
        ("rms", [-3, 4], (25 / 2) ** 0.5),
        ("fit_intercept", [2, 5, 8], 2),
        ("fit_intercept", [-5], -5),
    ],
)
def test_signal_statistic_drives_limit(tmp_path, operation, samples, expected):
    raw = template("temperature-csv")
    (tmp_path / "temperature.csv").write_text("temperature\n" + "\n".join(map(str, samples)))
    raw["steps"][1]["args"]["operation"] = operation
    limits = raw["steps"][2]["args"]
    limits["lower"]["value"] = expected - 1e-12
    limits["upper"]["value"] = expected + 1e-12
    run = evaluate(raw, tmp_path)
    assert run["verdict"] == "PASS"
    assert run["steps"][1]["output"] == pytest.approx(expected)
    assert run["steps"][1]["unit"] == "degC"


@pytest.mark.parametrize(
    ("settings", "samples", "expected"),
    [
        ({"operation": "interpolate", "index": 0.25}, [2, 6], 3),
        ({"operation": "interpolate", "index": -0.5}, [2, 6], 0),
        ({"operation": "moving_average", "window": 2}, [1, 4, 8], 6),
        ({"operation": "first_order_lowpass", "interval_s": 1, "time_constant_s": 1}, [0, 1], 0.6321205588),
        ({"operation": "pid", "kp": 1, "ki": 2, "kd": 3, "setpoint": 5, "interval_s": 0.5}, [1, 2], 4),
        ({"operation": "fuzzy", "setpoint": 2, "error_span": 2, "output_span": 3}, [1], 1.5),
        ({"operation": "fuzzy", "setpoint": -5, "error_span": 2, "output_span": 3}, [1], -3),
        ({"operation": "solve_2x2", "a11": 2, "a12": 1, "a21": 1, "a22": -1, "component": 2}, [5, 1], 1),
    ],
)
def test_configured_calculation_drives_limit(tmp_path, settings, samples, expected):
    raw = template("temperature-csv")
    (tmp_path / "temperature.csv").write_text("temperature\n" + "\n".join(map(str, samples)))
    raw["steps"][1]["args"].update(settings)
    limits = raw["steps"][2]["args"]
    limits["lower"]["value"] = expected - 1e-9
    limits["upper"]["value"] = expected + 1e-9
    result = evaluate(raw, tmp_path)
    assert result["verdict"] == "PASS"
    assert result["steps"][1]["output"] == pytest.approx(expected)


def test_singular_system_reports_error(tmp_path):
    raw = template("temperature-csv")
    (tmp_path / "temperature.csv").write_text("temperature\n1\n2")
    raw["steps"][1]["args"].update(operation="solve_2x2", a11=1, a12=1, a21=2, a22=2, component=1)
    result = evaluate(raw, tmp_path)
    assert result["verdict"] == "ERROR"
    assert result["reason_code"] == "BAD_SAMPLE"
