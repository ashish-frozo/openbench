import hashlib
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from typer.testing import CliRunner

from openbench.adapters import daqmx
from openbench.cli import app


def fake_driver(monkeypatch, values):
    driver = MagicMock()
    task = driver.Task.return_value.__enter__.return_value
    task.devices = [SimpleNamespace(name="Dev1", product_type="test device", dev_is_simulated=True)]
    task.timing.samp_clk_rate = 512
    task.read.return_value = values
    monkeypatch.setattr(daqmx, "import_module", lambda _: driver)
    return driver, task


@pytest.mark.parametrize(
    ("channels", "values"), [(["Dev1/ai0"], [1.25, 1.5]), (["Dev1/ai0", "Dev1/ai1"], [[1.25, 1.5], [2, 3]])]
)
def test_capture_and_replay(tmp_path, monkeypatch, channels, values):
    driver, task = fake_driver(monkeypatch, values)
    out = tmp_path / "capture"
    result = daqmx.capture(channels, 500, 2, 5, out)
    assert result["simulated"] and result["configured_rate_hz"] == 512
    assert result["csv_sha256"] == hashlib.sha256((out / "samples.csv").read_bytes()).hexdigest()
    assert json.loads((out / "capture.json").read_text()) == result
    driver.Task.assert_called_once()
    assert task.ai_channels.add_ai_voltage_chan.call_count == len(channels)
    task.timing.cfg_samp_clk_timing.assert_called_once_with(
        500, sample_mode=driver.constants.AcquisitionType.FINITE, samps_per_chan=2
    )
    task.read.assert_called_once_with(number_of_samples_per_channel=2, timeout=2 / 512 + 5)
    driver.Task.return_value.__exit__.assert_called_once()
    with pytest.raises(ValueError, match="new directory"):
        daqmx.capture(channels, 500, 2, 5, out)
    evidence = tmp_path / "evidence"
    run = CliRunner().invoke(app, ["run", str(out / "replay.yaml"), "--out", str(evidence)])
    assert run.exit_code == 0, run.output
    replay = json.loads((evidence / "run.json").read_bytes())
    assert replay["mode"] == "simulation"
    assert replay["csv_hashes"] == {f"input-{i}": result["csv_sha256"] for i in range(1, len(channels) + 1)}
    assert [sample["value"] for sample in replay["samples"]] == (
        [1.25, 1.5] if len(channels) == 1 else [1.25, 1.5, 2, 3]
    )


@pytest.mark.parametrize("values", [[], [float("nan"), 0]])
def test_bad_capture_never_creates_output(tmp_path, monkeypatch, values):
    driver, _ = fake_driver(monkeypatch, values)
    out = tmp_path / "capture"
    with pytest.raises(ValueError):
        daqmx.capture(["Dev1/ai0"], 500, 2, 5, out)
    driver.Task.return_value.__exit__.assert_called_once()
    assert not out.exists()


def test_capture_refuses_unattended_cli(tmp_path, monkeypatch):
    monkeypatch.setenv("CI", "1")
    result = CliRunner().invoke(
        app,
        [
            "daq-capture",
            "Dev1/ai0",
            "--rate",
            "100",
            "--range-v",
            "5",
            "--samples",
            "2",
            "--out",
            str(tmp_path),
        ],
    )
    assert result.exit_code == 2
    assert "interactive local operator" in result.output
