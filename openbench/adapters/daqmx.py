"""Supervised finite voltage captures from one NI-DAQmx device."""

import csv
import hashlib
import io
import math
import re
from importlib import import_module
from pathlib import Path

from openbench.adapters import MAX_SAMPLES, inspect_csv
from openbench.engine import utc_now
from openbench.schema import Workflow, dump_yaml
from openbench.services.reports import atomic_write, json_bytes


def capture(channels: list[str], rate: float, samples: int, limit: float, out: Path):
    if (
        not channels
        or len({channel.casefold() for channel in channels}) != len(channels)
        or len(channels) > 32
    ):
        raise ValueError("Choose 1–32 unique voltage input channels.")
    if any(not re.fullmatch(r"[A-Za-z][\w-]{0,63}/ai[0-9]{1,4}", c, re.ASCII) for c in channels):
        raise ValueError("Use individual physical input names such as Dev1/ai0.")
    if len({c.partition("/")[0].lower() for c in channels}) != 1:
        raise ValueError("Select channels on the same device for a shared sample clock.")
    if not (2 <= samples and samples * len(channels) <= MAX_SAMPLES):
        raise ValueError("Use at least two scans and at most 10,000 total input values.")
    if not math.isfinite(rate) or rate <= 0 or samples / rate > 120:
        raise ValueError("Choose a finite positive sample rate for a capture of at most 120 seconds.")
    if not math.isfinite(limit) or limit <= 0:
        raise ValueError("The symmetric voltage range must be finite and positive.")
    if out.exists():
        raise ValueError("Choose a new directory for the capture.")
    try:
        driver = import_module("nidaqmx")
    except ModuleNotFoundError as exc:
        raise ValueError("Install the NI-DAQmx driver and the nidaqmx Python package.") from exc

    with driver.Task() as task:
        for channel in channels:
            task.ai_channels.add_ai_voltage_chan(channel, min_val=-limit, max_val=limit)
        task.timing.cfg_samp_clk_timing(
            rate, sample_mode=driver.constants.AcquisitionType.FINITE, samps_per_chan=samples
        )
        task.control(driver.constants.TaskMode.TASK_COMMIT)
        (device,) = task.devices
        actual_rate = task.timing.samp_clk_rate
        if not math.isfinite(actual_rate) or actual_rate <= 0 or samples / actual_rate > 120:
            raise ValueError("The configured sample clock exceeds the capture time limit.")
        metadata = {
            "source": "ni-daqmx",
            "device": device.name,
            "model": device.product_type,
            "simulated": device.dev_is_simulated,
            "channels": channels,
            "unit": "V",
            "requested_range_v": [-limit, limit],
            "samples_per_channel": samples,
            "requested_rate_hz": rate,
            "configured_rate_hz": actual_rate,
            "host_start_utc": utc_now(),
        }
        task.start()
        columns = task.read(number_of_samples_per_channel=samples, timeout=samples / actual_rate + 5)
        metadata["host_read_completed_utc"] = utc_now()
    if len(channels) == 1:
        columns = [columns]
    if len(columns) != len(channels) or any(len(column) != samples for column in columns):
        raise ValueError("The driver returned an incomplete capture.")
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["scan_index", *channels])
    for index, values in enumerate(zip(*columns, strict=True)):
        if not all(math.isfinite(value) for value in values):
            raise ValueError("The driver returned a non-finite voltage.")
        writer.writerow([index, *values])
    data = buffer.getvalue().encode()
    inspect_csv(data)
    metadata["csv_sha256"] = hashlib.sha256(data).hexdigest()
    replay = Workflow.model_validate(
        {
            "schema_version": "1.0",
            "id": "daqmx-replay",
            "name": "NI voltage capture replay",
            "steps": [
                {
                    "id": f"input-{i}",
                    "type": "import_csv",
                    "args": {"file": "samples.csv", "column": channel, "unit": "V"},
                }
                for i, channel in enumerate(channels, start=1)
            ],
            "metadata": {
                "source": "NI-DAQmx simulated device" if metadata["simulated"] else "NI-DAQmx device",
                "capture_csv_sha256": metadata["csv_sha256"],
            },
        }
    )
    out.mkdir(parents=True, exist_ok=False)
    atomic_write(out / "samples.csv", data)
    atomic_write(out / "capture.json", json_bytes(metadata))
    atomic_write(out / "replay.yaml", dump_yaml(replay).encode())
    return metadata
