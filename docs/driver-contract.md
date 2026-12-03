# Driver contract and hardware policy

OpenBench 0.1 delivers simulator and CSV adapters. The meter protocol defines profile identity, opening a session, reading a finite quantity with a deadline, and closing the session. The engine closes opened sessions on PASS, FAIL, ERROR, or cancellation.

A P1 physical adapter requires one explicitly supported, safely configured meter, an owner-selected local resource address, confirmed identity/unit/range and operator authorization to measure. A P1 review must cover vendor documentation, manual read preview, short operation deadlines, transport failure, and closure. Record the actual instrument and test conditions locally. Redact identifying details before sharing. Hardware use stays supervised and read-only. CLI automation is simulation-only.

The project has no validated physical adapter or calibration claims. The current UI and CLI explicitly reject live operation.

## First adapter candidate

The **Siglent SDM3055 over wired LAN** is the first candidate for the ordinary DC voltage workflow. Its documented SCPI interface and 5½-digit resolution make it suitable for repeating low-voltage bench measurements. The standard model is sufficient for a single-input pilot. The optional scanner model adds a capability outside the first adapter's scope. [Manufacturer specifications](https://siglentna.com/product/sdm3055/)

The supervised pilot must verify instrument identity and firmware, read the configured measurement function and range, and document query behavior before advertising support. The manual distinguishes acquiring a reading from fetching readings already in memory. The pilot should verify that the integration never represents old readings as fresh samples and that connection failures surface as errors. [Manufacturer programming guide](https://siglentna.com/download/2563/)

For an India-based purchase or loan, request the exact SDM3055 variant, local warranty terms and landed price from a supplier. Test with a borrowed unit if one is available. [India supplier product page](https://primionics.com/Products/Test%20%26%20Measurement/Digital%20Multimeters/siglent-sdm3055-series.html)

## Experimental supervised preview

Install the optional bench dependencies with `uv sync --extra bench`. At the bench, run `uv run --extra bench openbench meter-preview <private-meter-ip>` from an interactive terminal. The preview uses the manufacturer's LAN socket interface on port 5025. It checks the device identity and the configured DC voltage range, asks the operator to compare that range with the front panel, and reads one stored value with its units. Overload, missing readings and incompatible replies produce an error.

The command uses only `*IDN?`, `CONF?` and `DATA:LAST?`. The last query reads instrument memory. Its acquisition time is unknown. The preview is separate from simulator runs, reports and pass/fail decisions. The profile has been tested with scripted replies and a local TCP socket emulator through the VISA backend. Physical communication, firmware compatibility and measurement provenance still require a supervised bench test. [Siglent SDM programming guide](https://siglentna.com/download/2563/)

## Finite NI voltage capture and replay

On a bench host with the NI-DAQmx driver and a configured device, run the command below from a local terminal. Substitute the physical input names, per-channel sample count, scan rate and input range for your setup. Verify the voltage range and wiring against the device manual before confirming.

```sh
uv run --with nidaqmx==1.7.0 openbench daq-capture Dev1/ai0 Dev1/ai1 --rate 1000 --samples 100 --range-v 5 --out capture-001
openbench run capture-001/replay.yaml --out capture-001-analysis
```

The command configures one finite analog-input task with an internal hardware sample clock. Each CSV row contains one scan. On multiplexed devices the ADC samples channels successively within that scan. Relative nominal scan time in seconds is the scan index divided by the configured rate. The UTC timestamps in `capture.json` bound the host acquisition call. The metadata also records the NI device name and model, whether NI reports a simulated device, input channels, requested voltage range, configured sample rate, and the CSV hash.

Replay imports the saved columns into an ordinary offline workflow. Add calculation and assertion steps to that workflow to analyze the recorded samples. The original capture directory includes the CSV, metadata and replay YAML; use a new directory for every capture. Physical timing and voltage accuracy require verification with the actual device. [NI task API](https://nidaqmx-python.readthedocs.io/en/stable/task.html)
