"""Entrypoint embedded in a frozen, single-workflow operator program."""

import argparse
import signal
import sys
import threading
from pathlib import Path

from openbench.engine import execute, load_workflow, prepare
from openbench.services.reports import generate


def main():
    parser = argparse.ArgumentParser(
        description="Run this bundled OpenBench simulation and write its report."
    )
    parser.add_argument("--out", type=Path, help="New directory for the run evidence")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    project = Path(sys._MEIPASS) / "project"
    result = prepare(load_workflow(project / "workflow.yaml"), project, {}, args.seed)
    destination = args.out or Path.cwd() / f"run-{result['id']}"
    try:
        destination.mkdir(parents=True, exist_ok=False)
    except OSError as exc:
        parser.exit(2, f"Cannot create the output directory: {exc}\n")
    cancel = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: cancel.set())
    execute(result, project, cancel)
    generate(result, destination)
    print(f"{result['verdict']} · Simulation · {destination / 'report.html'}")
    raise SystemExit({"PASS": 0, "FAIL": 1, "ERROR": 2, "CANCELED": 3}[result["verdict"]])
