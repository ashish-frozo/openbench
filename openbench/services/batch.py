"""Run independent simulator workflows in bounded parallel workers."""

from concurrent.futures import ThreadPoolExecutor

from openbench.adapters import ReadError
from openbench.engine import execute, load_workflow, prepare
from openbench.services.reports import atomic_write, generate, json_bytes


def run_batch(workflows, out, jobs, seed, source_revision, cancel):
    if not 1 <= len(workflows) <= 32 or not 1 <= jobs <= 4:
        raise ValueError("Choose 1–32 workflows and 1–4 workers.")
    out.mkdir(parents=True, exist_ok=False)

    def run_one(item):
        index, path = item
        row = {"index": index, "file": path.name}
        if cancel.is_set():
            return {**row, "verdict": "CANCELED", "message": "Canceled before starting."}
        try:
            run = prepare(load_workflow(path), path.parent, {}, seed, source_revision)
            execute(run, path.parent, cancel)
            row.update(
                run_id=run["id"], workflow_id=run["workflow"]["id"], workflow_sha256=run["workflow_sha256"]
            )
            directory = out / f"run-{index:02d}"
            generate(run, directory)
            return {**row, "verdict": run["verdict"], "manifest": f"{directory.name}/manifest.json"}
        except (OSError, ValueError, ReadError) as exc:
            return {**row, "verdict": "ERROR", "message": str(exc)}

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        runs = list(pool.map(run_one, enumerate(workflows, start=1)))
    verdicts = {row["verdict"] for row in runs}
    verdict = next(value for value in ("CANCELED", "ERROR", "FAIL", "PASS") if value in verdicts)
    summary = {"schema_version": "1.0", "mode": "simulation", "seed": seed, "verdict": verdict, "runs": runs}
    atomic_write(out / "batch.json", json_bytes(summary))
    return summary
