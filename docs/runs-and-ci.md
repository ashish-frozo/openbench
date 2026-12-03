# Runs, reporting, and CI

Use a fixed seed and an explicit source revision in CI. The CLI and browser use the same engine and evidence serializers. Control result interpretation with assertions, which record finite values, arguments, inclusive/exclusive bounds, verdicts, and timestamps. A measured FAIL allows later independent steps to complete. Infrastructure errors stop further work and preserve partial results.

```sh
openbench validate workflow.yaml
openbench run workflow.yaml --mode simulation --seed 42 --source-revision YOUR_COMMIT --out artifacts
openbench compare baseline/run.json artifacts/run.json --json
```

Use `--param min_v=3.35` to override a named numeric parameter on an individual run. Copy the original YAML and any referenced CSV when reproducing a run. The artifact manifest records hashes of the exported evidence files, including the Word report. The [run 1.0 schema](run-1.0.schema.json) describes the terminal evidence JSON. A report can be opened in a browser directly from disk.

| Exit | Meaning |
| --- | --- |
| 0 | Assertions passed. |
| 1 | At least one assertion failed. |
| 2 | The workflow was invalid or an infrastructure operation failed. |
| 3 | The run was canceled. |

The CLI supports machine-readable summaries with `--json` and sends human-readable diagnostics to stderr when applicable. JUnit reports assertion failures as failures, infrastructure failures as errors, and canceled/disabled steps as skipped with a reason. Gate on the CLI exit code as well as processing JUnit. Upload only selected artifacts reviewed for sharing.

## Troubleshooting

- **Invalid earlier output**. Move the measuring or aggregate step before its consumer and enable it. Select a matching sample or value output.
- **Unit mismatch**. Use the measurement unit on both bounds. Choose a fixture with that unit.
- **READ_TIMEOUT**. Check the fixture and step timeout. The intentionally timed-out voltage fixture demonstrates ERROR.
- **BAD_SAMPLE**. Check the CSV header, finite decimal syntax and row count. The invalid simulator fixture also demonstrates this diagnostic.
- **INTERRUPTED**. The service stopped during the run. Open the recovered evidence and start a new run if needed.
- **DEVICE_UNAVAILABLE**. Check the project-local source. Live instruments require a future approved adapter.
- **EXPORT_ERROR**. Check the workspace's storage permissions and free space.

Compare identical measurement context for a quantitative delta. A changed fixture, seed, unit, selected CSV, or measurement definition is labelled as a different context. To approve a baseline, select an existing completed run, add a note, and confirm. Each approval is stored in the workspace. Unchanged fixture values can be reproduced across revisions with different acceptance limits.

By default workspace history lives in `.openbench` underneath the selected directory. Back up the workspace with the service stopped for a complete copy including the evidence files. For database-only backups use SQLite's backup API. A restarted service marks any uncompleted run as interrupted.

## Parallel simulator batches

Run independent workflow files together with the same seed. Each workflow reads CSV inputs relative to its own YAML and runs its blocks in order. Choose a new output directory.

```sh
openbench batch examples/voltage-stability/workflow.yaml examples/repeated-resistance/workflow.yaml --jobs 2 --out batch-results --json
```

A batch accepts 1–32 files and 1–4 workers. Each run gets a numbered directory with its reports, JUnit results and checksummed artifact manifest. The top-level `batch.json` lists results in input order, including errors for files that could not start. Its manifest paths are relative to the batch directory. Ctrl+C cancels running and queued work. Cancellation takes precedence (exit 3), followed by errors (2), failed assertions (1), and passes (0).

## Author-defined workflow tests

Run the [voltage test suite](../examples/voltage-stability/tests.yaml) from the repository root.

```sh
openbench test examples/voltage-stability/workflow.yaml examples/voltage-stability/tests.yaml --json
```

Each entry in `cases` names an independent simulation and gives its expected terminal `verdict`. Optionally override built-in meter fixtures by resource ID, numeric parameters by name, and the random seed (default 42). Under `steps`, check the expected status by step ID. For a numeric output, add `value` and an optional absolute tolerance `abs_tol` in the output's unit. An expected FAIL or ERROR counts as a passing test when every expectation matches.

The command runs cases in order without editing the workflow or creating a workspace. Exit 0 means all expectations matched, 1 means a mismatch, and 2 means a suite or workflow input could not be loaded or validated.

## Measurement interchange

Export a completed run to a new external SQLite database. The `runs` table identifies the workflow revision, mode and verdict. The `samples` table contains measurements in acquisition order, including unit, timestamp, resource and synthetic flag.

```sh
openbench export-measurements artifacts/run.json measurements.sqlite
sqlite3 measurements.sqlite 'SELECT step_id, value, unit FROM samples ORDER BY rowid'
```

Install the optional TDMS support with `uv sync --extra tdms`. TDMS export creates a group per measurement step with value, elapsed milliseconds and timestamp channels. To use a TDMS recording as a workflow input, convert one numeric channel to CSV, select its `value` column in an Import CSV step and specify its measurement unit. Each conversion requires a fresh output path.

```sh
openbench export-measurements artifacts/run.json measurements.tdms
openbench import-tdms measurements.tdms readings value readings.csv
```

## Distributing an operator

On macOS, `openbench build-operator workflow.yaml --macos-installer` produces an unsigned package that installs the operator in `/usr/local/bin`. Use `--shared-library` to build a directory containing a C header, shared library and the workflow executable. Keep those files together. Call `openbench_run(output_directory, seed)` with a new output directory. The function waits for completion and returns the operator exit code, or −1 if it cannot launch or collect the operator. The macOS library has been exercised through Python ctypes.
