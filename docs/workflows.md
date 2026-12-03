# Workflow and simulator reference

Workflows are UTF-8 YAML mappings conforming to the [workflow 1.0 schema](workflow-1.0.schema.json). Imports cap input at 128 KiB and 24 nesting levels. Duplicate keys, explicit tags, YAML anchors and aliases are rejected. A saved workflow can be downloaded as ordinary YAML.

| Field | Meaning |
| --- | --- |
| `schema_version` | Required literal string `"1.0"`. |
| `id`, `name` | Stable workflow family identifier and display name. IDs begin with a lower-case letter and use lower-case letters, digits, hyphens, or underscores. |
| `description`, `metadata` | Optional plain-text documentation. |
| `mode` | `simulation`. |
| `resources` | Logical aliases pointing to built-in `simulated-meter` fixtures. |
| `parameters` | Named numeric defaults and units that can be reused in range limits or overridden on a run. |
| `steps` | Up to 100 ordered entries. Each has a unique ID, a type, optional label, optional enabled flag, type-specific arguments, and a timeout in milliseconds (default 2,000). |

| Step | Arguments and outputs |
| --- | --- |
| Measure | Explicit resource, quantity, 1–1,000 readings, interval in milliseconds. Optional `until: {lower: 3.29, upper: 3.31}` stops when a reading reaches either bound or lies between them, in the selected quantity's unit. Provides `id.samples`. |
| Import CSV | Workspace-relative .csv file, column name and declared unit. Provides `id.samples`. |
| Aggregate | Earlier sample reference and mean, min, max, median, or population standard deviation. Provides `id.value` in the original unit. |
| Scale and offset | Multiplies an earlier scalar by a dimensionless scale factor and adds a fixed offset in the input unit. Provides `id.value` in that same unit. |
| Assert range | Numeric earlier reference, two unit-matched finite bounds, and inclusive or exclusive endpoints. A bound is a parameter reference or a fixed value and unit. |
| Wait | Duration in milliseconds within the step timeout and two-minute run limit. |
| Note | Plain text. |
| Annotate | An earlier sample or value reference and a plain-text label. |
| Report | Optional report title. All terminal runs generate evidence automatically. |

The allowed units are V, A, ohm, degC, Hz, ms, and dimensionless. Limits use the exact numeric bounds without implicit conversion or tolerance. Disabled steps record SKIPPED. References to them must be corrected or disabled before running.

Select **Stop when a reading is in range** to use the reading count as an attempt cap. A match yields PASS. Exhausting the cap yields FAIL with `RANGE_NOT_REACHED`; later blocks can inspect the collected samples or choose a pass/fail path. A timeout yields ERROR with `READ_TIMEOUT`. Every completed reading, including a match or partial run, appears in the sample evidence.

The Aggregate step also accepts `rms`, `fit_intercept`, and `fft_peak_amplitude`. Each returns a scalar in the input unit that a Check limits step can consume. The fit intercept is the least-squares fitted value at sample index zero. FFT peak amplitude uses the largest one-sided bin including DC, pads to the next power of two, and normalizes by the original sample count. A single reading has an FFT amplitude equal to its absolute value.

In the statistic inspector, the following calculations accept a sample series and return one value in its unit. They also run from exported YAML.

| Operation | Meaning of the result |
| --- | --- |
| `interpolate` | Linear interpolation at fractional sample `index`, starting at zero. Outside the series, the nearest segment extends linearly. One sample gives a constant. |
| `moving_average` | Mean of the last `window` samples, or all available samples for a shorter series. |
| `first_order_lowpass` | Final state of a first-order filter initialized with the first reading. Each subsequent input is held constant for `interval_s` seconds with time constant `time_constant_s`. |
| `pid` | Offline PID output at the last sample for constant `setpoint`. The error is setpoint minus measurement. The integral uses rectangular updates from zero at `interval_s`; the derivative starts at zero. Choose gains for output in the input unit. |
| `fuzzy` | Offline three-rule controller. A negative, zero, or positive error has singleton output at minus `output_span`, zero, or plus `output_span`. Membership weights vary linearly up to `error_span` and saturate beyond it. |
| `solve_2x2` | Component 1 or 2 of a two-equation linear system. Enter four dimensionless coefficients and supply exactly two right-hand-side readings. A singular system produces an error. |

## Fixture authoring

The built-in [fixture examples](../examples/fixtures/) define an ID, unit, seed, numeric sequence, and optional delay or error mode. To contribute a fixture, add it to the packaged fixture catalog and write deterministic expected values. Preserve existing IDs if changing a sequence would alter established evidence. The base seed reads from the start of the sequence. Changing the seed rotates the deterministic sequence, and longer runs cycle it.

CSV requires a unique column header and finite values using a decimal point. The maximum size is 1 MB and 10,000 rows, with a total cap of 10,000 samples per run. Place the file inside the selected workspace. When using the CLI, place it relative to the workflow file. The synthetic temperature template copies its supplied sample to a new file and preserves files already present. Check the sample flag and source digest for provenance.

## Import CSV in the editor

Add an **Import CSV** step, choose a local file in its inspector, and select **Import and preview CSV**. Review the first five rows and choose a column that contains finite decimals throughout. Select **Use CSV column**, then set its engineering unit. The workflow references a content-addressed copy saved under the workspace. To replay on another machine, move that CSV alongside the exported YAML using the path saved in the step.

## Reuse a set of steps

In **Edit workflow**, open **Repeat a group**, select the first and last block, and enter the total number of passes. Inserting the repeat adds editable copies in execution order. References inside a pass point to that pass's copies. External inputs, parameters and meter resources stay shared. Downstream blocks retain their original input until you select another. The expanded workflow must fit the 100-step limit. Undo removes the entire insertion.

After a **Check limits** block, select **Run this block** in a later block to choose the pass or fail path. An unselected path records a skipped step and downstream blocks requiring its output also skip. An independent block with **Always** resumes execution after either path. A failed limit check still marks the overall run FAIL. YAML example for a step that runs after a failed check:

```yaml
- id: failed-note
  type: note
  when: {check: limits, status: FAIL}
  args: {text: Outside the configured limits}
```

Open **Reusable blocks** in the workspace sidebar. Name the block and enter the first and last step numbers. Include earlier steps that the selected range references. Save the block, then use **Insert** in any project open in the same browser and workspace. Choose an insertion point with a sequence plus button or append the block at the end. Each inserted copy gets independent resource aliases, parameters, and step references as needed. Blocks live in browser storage. Once inserted, their expanded steps travel with exported YAML.
