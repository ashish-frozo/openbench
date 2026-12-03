"""Command-line entry points for authoring, running and serving OpenBench."""

import json
import os
import shutil
import signal
import threading
from pathlib import Path
from typing import Annotated

import typer

from openbench.adapters import DATA, TEMPLATE_IDS
from openbench.adapters import template as load_template
from openbench.engine import execute, load_workflow, prepare
from openbench.schema import dump_yaml
from openbench.services.compare import compare as compare_runs
from openbench.services.reports import ARTIFACTS, atomic_write, generate
from openbench.validation import WorkflowError
from openbench.validation import validate as validate_workflow

app = typer.Typer(no_args_is_help=True, pretty_exceptions_show_locals=False)


def diagnostic(exc, as_json):
    issues = (
        exc.issues
        if isinstance(exc, WorkflowError)
        else [{"code": "SCHEMA_INVALID", "message": str(exc), "field_path": ""}]
    )
    if as_json:
        typer.echo(json.dumps({"errors": issues}))
    else:
        for item in issues:
            typer.echo(f"{item['field_path'] or 'workflow'}: {item['message']}", err=True)
    raise typer.Exit(2)


@app.command()
def init(directory: Path, template: str = "voltage-stability"):
    """Create a starter workflow without overwriting an existing project."""
    if template not in TEMPLATE_IDS:
        diagnostic(ValueError("Choose a template from: " + ", ".join(TEMPLATE_IDS)), False)
    directory.mkdir(parents=True, exist_ok=True)
    paths = [directory / "workflow.yaml"]
    if template == "temperature-csv":
        paths.append(directory / "temperature.csv")
    if any(path.exists() for path in paths):
        diagnostic(ValueError("The destination already has a project file."), False)
    with paths[0].open("x", encoding="utf-8") as file:
        file.write(dump_yaml(validate_workflow(load_template(template))))
    if len(paths) > 1:
        with paths[1].open("xb") as file, (DATA / "temperature.csv").open("rb") as source:
            shutil.copyfileobj(source, file)
    typer.echo(paths[0])


@app.command()
def validate(workflow: Path, as_json: bool = typer.Option(False, "--json")):
    """Check YAML, step references, resource bindings and limits."""
    try:
        validate_workflow(load_workflow(workflow), workspace=workflow.parent)
    except (ValueError, OSError) as exc:
        diagnostic(exc, as_json)
    typer.echo('{"valid":true}' if as_json else "Workflow valid.")


@app.command()
def run(
    workflow: Path,
    mode: str = "simulation",
    seed: int = 42,
    out: Path = Path("artifacts"),
    source_revision: str | None = None,
    param: Annotated[
        list[str] | None, typer.Option("--param", help="Override a numeric parameter with NAME=VALUE.")
    ] = None,
    as_json: bool = typer.Option(False, "--json"),
):
    """Execute a local simulator workflow and export its evidence."""
    if mode != "simulation":
        diagnostic(ValueError("DEVICE_UNAVAILABLE: Only simulation is available."), as_json)
    try:
        parameters = {}
        for item in param or []:
            name, separator, value = item.partition("=")
            if not separator or name in parameters:
                raise ValueError("Use --param NAME=VALUE once for each override.")
            parameters[name] = float(value)
        result = prepare(load_workflow(workflow), workflow.parent, parameters, seed, source_revision)
        out.mkdir(exist_ok=True, parents=True)
        lock = out / ".openbench-export"
        with lock.open("x"):
            pass
    except (ValueError, OSError) as exc:
        diagnostic(exc, as_json)
    try:
        if any(os.path.lexists(out / name) for name in ARTIFACTS):
            diagnostic(ValueError("Choose a fresh output directory."), as_json)
        cancel = threading.Event()
        previous = signal.signal(signal.SIGINT, lambda *_: cancel.set())
        try:
            execute(result, workflow.parent, cancel)
        finally:
            signal.signal(signal.SIGINT, previous)
        generate(result, out)
    except OSError as exc:
        diagnostic(exc, as_json)
    finally:
        lock.unlink(missing_ok=True)
    if as_json:
        typer.echo(
            json.dumps({key: result[key] for key in ("id", "verdict", "reason_code", "workflow_sha256")})
        )
    else:
        typer.echo(f"{result['verdict']} · Simulation · {out}")
        if result.get("message"):
            typer.echo(result["message"], err=True)
    raise typer.Exit({"PASS": 0, "FAIL": 1, "ERROR": 2, "CANCELED": 3}[result["verdict"]])


@app.command()
def compare(baseline: Path, candidate: Path, as_json: bool = typer.Option(False, "--json")):
    """Compare two exported run.json artifacts."""
    try:
        values = [json.loads(path.read_text(encoding="utf-8")) for path in (baseline, candidate)]
        result = compare_runs(*values)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        diagnostic(exc, as_json)
    typer.echo(
        json.dumps(result, indent=2)
        if as_json
        else (
            ("Comparable" if result["comparable"] else "Different measurement context")
            + f" · {result['baseline_verdict']} → {result['candidate_verdict']}"
            + "".join(
                f"\n{row['step_id']}: {row['baseline']} → {row['candidate']}" for row in result["steps"]
            )
        )
    )


@app.command()
def serve(workspace: Path = Path("."), port: int = typer.Option(8765, min=1024, max=65535)):
    """Start the localhost workspace UI."""
    import uvicorn

    from openbench.api import create_app

    uvicorn.run(
        create_app(workspace, port), host="127.0.0.1", port=port, proxy_headers=False, access_log=False
    )


@app.command()
def demo(out: Path = Path("demo")):
    """Prepare the Voltage stability example and write a baseline run."""
    init(out, "voltage-stability")
    run(out / "workflow.yaml", "simulation", 42, out / "artifacts", None, None, False)


@app.command("schema")
def export_schema(out: Path, kind: str = "workflow"):
    """Write the versioned workflow or run-evidence JSON Schema."""
    from openbench.schema import workflow_schema
    from openbench.schema.evidence import run_schema

    schemas = {"workflow": workflow_schema, "run": run_schema}
    if kind not in schemas:
        diagnostic(ValueError("Choose workflow or run."), False)
    atomic_write(out, (json.dumps(schemas[kind](), indent=2) + "\n").encode())


@app.command("build-operator")
def build_operator_command(
    workflow: Path, out: Path = Path("operators"), macos_installer: bool = False, shared_library: bool = False
):
    """Build a native, single-workflow simulator executable for this OS."""
    import subprocess

    from openbench.adapters import ReadError
    from openbench.services.operator import build_macos_installer, build_operator, build_operator_library

    try:
        if shared_library and macos_installer:
            raise ValueError("Choose one build target per invocation.")
        builder = (
            build_macos_installer
            if macos_installer
            else build_operator_library
            if shared_library
            else build_operator
        )
        typer.echo(builder(workflow, out))
    except (ValueError, OSError, ReadError, subprocess.CalledProcessError) as exc:
        diagnostic(exc, False)


@app.command("meter-preview")
def meter_preview(address: str):
    """Supervised experimental Siglent SDM3055 stored DC reading over wired LAN."""
    import sys

    from openbench.adapters.siglent import preview

    if not sys.stdin.isatty() or os.environ.get("CI"):
        diagnostic(ValueError("Meter preview requires an interactive local operator."), False)
    if not typer.confirm(f"Connect to your preconfigured SDM3055 at {address} for a supervised preview?"):
        raise typer.Abort()
    try:
        value = preview(
            address,
            lambda limit: typer.confirm(
                f"SDM3055 reports a {limit:g} V DC range. Confirm the front panel matches and read stored value?"
            ),
        )
    except Exception as exc:
        diagnostic(exc, False)
    typer.echo(f"Instrument memory · {value:g} V DC · acquisition time unknown")


@app.command()
def batch(
    workflows: list[Path],
    out: Path = Path("batch-artifacts"),
    jobs: int = typer.Option(2, min=1, max=4),
    seed: int = 42,
    source_revision: str | None = None,
    as_json: bool = typer.Option(False, "--json"),
):
    """Run up to 32 independent simulator workflows concurrently."""
    from openbench.services.batch import run_batch

    cancel = threading.Event()
    previous = signal.signal(signal.SIGINT, lambda *_: cancel.set())
    try:
        result = run_batch(workflows, out, jobs, seed, source_revision, cancel)
    except (ValueError, OSError) as exc:
        diagnostic(exc, as_json)
    finally:
        signal.signal(signal.SIGINT, previous)
    typer.echo(
        json.dumps(result)
        if as_json
        else f"{result['verdict']} · {len(workflows)} workflows · {out / 'batch.json'}"
    )
    raise typer.Exit({"PASS": 0, "FAIL": 1, "ERROR": 2, "CANCELED": 3}[result["verdict"]])


@app.command("test")
def test_workflow(workflow: Path, suite: Path, as_json: bool = typer.Option(False, "--json")):
    """Run author-defined simulator cases from a YAML suite."""
    from openbench.services.workflow_tests import run_suite

    try:
        rows = run_suite(workflow, suite)
    except (OSError, ValueError) as exc:
        diagnostic(exc, as_json)
    if as_json:
        typer.echo(json.dumps(rows))
    else:
        for row in rows:
            status = "FAIL" if row["failures"] else "PASS"
            typer.echo(f"{status} · {row['case']} (workflow {row['verdict']})")
            for failure in row["failures"]:
                typer.echo(f"  {failure}")
    raise typer.Exit(int(any(row["failures"] for row in rows)))


@app.command("daq-capture")
def daq_capture(
    channels: list[str],
    out: Annotated[Path, typer.Option(help="New capture directory.")],
    rate: Annotated[float, typer.Option(help="Requested scans per second.")],
    samples: Annotated[int, typer.Option(help="Number of samples per channel.")],
    range_v: Annotated[float, typer.Option(help="Symmetric input range in volts, e.g. 5 for ±5 V.")],
):
    """Capture finite voltage scans using one supervised NI-DAQmx task."""
    import sys

    from openbench.adapters.daqmx import capture

    if not sys.stdin.isatty() or os.environ.get("CI"):
        diagnostic(ValueError("DAQ capture requires an interactive local operator."), False)
    if not typer.confirm(
        f"Acquire {samples} voltage scans from {', '.join(channels)} at {rate:g} Hz with a ±{range_v:g} V range?"
    ):
        raise typer.Abort()
    try:
        metadata = capture(channels, rate, samples, range_v, out)
    except Exception as exc:
        diagnostic(exc, False)
    source = "simulated device" if metadata["simulated"] else "device"
    typer.echo(f"NI-DAQmx {source} · {out / 'capture.json'} · replay with {out / 'replay.yaml'}")


@app.command("export-measurements")
def export_measurements_file(evidence: Path, destination: Path):
    """Export run.json measurements to a new SQLite or TDMS file."""
    import sqlite3

    from openbench.services.interchange import export_measurements

    try:
        export_measurements(evidence, destination)
    except (OSError, ValueError, sqlite3.Error) as exc:
        diagnostic(exc, False)
    typer.echo(destination)


@app.command("import-tdms")
def import_tdms_file(source: Path, group: str, channel: str, destination: Path):
    """Convert one numeric TDMS channel into a workflow CSV input."""
    from openbench.services.interchange import import_tdms

    try:
        import_tdms(source, group, channel, destination)
    except (OSError, ValueError) as exc:
        diagnostic(exc, False)
    typer.echo(destination)


@app.command("mcp")
def mcp_server(
    workspace: Annotated[Path | None, typer.Option(exists=True, file_okay=False, resolve_path=True)] = None,
):
    """Serve OpenBench simulation tools over MCP stdio. Defaults to the bundled example data."""
    try:
        from openbench.mcp_server import create_server
    except ModuleNotFoundError as exc:
        if exc.name != "mcp":
            raise
        diagnostic(ValueError("Install the MCP extra with uv sync --extra mcp."), False)
    create_server(workspace or DATA).run(transport="stdio")
