"""Deterministic, bounded execution of immutable simulator workflows."""

import cmath
import logging
import math
import platform
import statistics
import sys
import threading
import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from openbench import __version__
from openbench.adapters import (
    MAX_SAMPLES,
    ReadError,
    SimulatedMeter,
    csv_path,
    fixture,
    load_csv,
    profile_digest,
    read_csv,
)
from openbench.schema import (
    UNITS,
    Aggregate,
    Annotate,
    AssertRange,
    ImportCsv,
    Measure,
    Note,
    Report,
    ScaleOffset,
    Wait,
    digest,
)
from openbench.validation import bound_value, validate


def fft_peak_amplitude(values):
    """Largest one-sided amplitude, including DC, on the inspector's zero-padded grid."""

    def fft(samples):
        if len(samples) == 1:
            return samples
        even, odd = fft(samples[::2]), fft(samples[1::2])
        rotated = [value * cmath.exp(-2j * math.pi * i / len(samples)) for i, value in enumerate(odd)]
        return [a + b for a, b in zip(even, rotated, strict=True)] + [
            a - b for a, b in zip(even, rotated, strict=True)
        ]

    count = len(values)
    size = 1 << (count - 1).bit_length()
    scale = max(map(abs, values)) or Decimal(1)
    bins = fft([float(value / scale) for value in values] + [0.0] * (size - count))
    peak = max(abs(bins[i]) * (1 if i in (0, size // 2) else 2) for i in range(size // 2 + 1))
    return Decimal(str(peak / count)) * scale


def fit_intercept(values):
    """Least-squares fitted value at sample index zero."""
    if len(values) == 1:
        return values[0]
    middle = Decimal(len(values) - 1) / 2
    mean = statistics.mean(values)
    slope = sum((i - middle) * (y - mean) for i, y in enumerate(values)) / sum(
        (i - middle) ** 2 for i in range(len(values))
    )
    return mean - slope * middle


OPERATIONS = {
    "mean": statistics.mean,
    "min": min,
    "max": max,
    "median": statistics.median,
    "stddev": statistics.pstdev,
    "rms": lambda values: (sum(value * value for value in values) / len(values)).sqrt(),
    "fft_peak_amplitude": fft_peak_amplitude,
    "fit_intercept": fit_intercept,
}


def signal_statistic(args, values):
    numbers = [Decimal(str(value)) for value in values]
    op = args.operation
    if op in OPERATIONS:
        return OPERATIONS[op](numbers)
    if op == "moving_average":
        return statistics.mean(numbers[-args.window :])
    if op == "interpolate":
        if len(numbers) == 1:
            return numbers[0]
        index = Decimal(str(args.index))
        left = max(0, min(len(numbers) - 2, math.floor(index)))
        return numbers[left] + (index - left) * (numbers[left + 1] - numbers[left])
    if op == "first_order_lowpass":
        alpha = Decimal(str(-math.expm1(-args.interval_s / args.time_constant_s)))
        state = numbers[0]
        for sample in numbers[1:]:
            state += alpha * (sample - state)
        return state
    if op == "pid":
        setpoint, dt = Decimal(str(args.setpoint)), Decimal(str(args.interval_s))
        errors = [setpoint - value for value in numbers]
        derivative = (errors[-1] - errors[-2]) / dt if len(errors) > 1 else 0
        return (
            Decimal(str(args.kp)) * errors[-1]
            + Decimal(str(args.ki)) * dt * sum(errors)
            + Decimal(str(args.kd)) * derivative
        )
    if op == "fuzzy":
        # Three singleton consequents with linear negative, zero, and positive memberships.
        error = (Decimal(str(args.setpoint)) - numbers[-1]) / Decimal(str(args.error_span))
        return Decimal(str(args.output_span)) * max(-1, min(1, error))
    if len(numbers) != 2:
        raise ReadError("BAD_SAMPLE", "The two-equation solver requires exactly two right-hand-side samples.")
    a, b, c, d = [Decimal(str(x)) for x in (args.a11, args.a12, args.a21, args.a22)]
    determinant = a * d - b * c
    if not determinant:
        raise ReadError("BAD_SAMPLE", "The coefficient matrix is singular.")
    x, y = numbers
    return (d * x - b * y if args.component == 1 else a * y - c * x) / determinant


def utc_now():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def prepare(raw, workspace, parameters, seed, source_revision=None):
    created_at = utc_now()
    validating_at = utc_now()
    workflow = validate(raw, parameters, workspace=workspace)
    result = snapshot(workflow, parameters, seed, source_revision)
    result["created_at"] = created_at
    moment = time.monotonic()
    for kind, timestamp in (("created", created_at), ("validating", validating_at), ("queued", utc_now())):
        result["events"].append(
            {
                "seq": len(result["events"]) + 1,
                "timestamp": timestamp,
                "relative_ms": round((time.monotonic() - moment) * 1000),
                "run_id": result["id"],
                "type": f"run_{kind}",
                "payload": {"state": kind},
            }
        )
    return result


def reproduction_command(seed, parameters):
    overrides = "".join(f" --param {key}={value!r}" for key, value in sorted(parameters.items()))
    return f"openbench run ./workflow.yaml --seed {seed}{overrides} --out ./artifacts"


def snapshot(workflow, parameters, seed, source_revision=None, run_id=None):
    raw = workflow.model_dump(mode="json", exclude_none=True)
    profiles = {
        alias: profile_digest(fixture(resource.fixture)) for alias, resource in workflow.resources.items()
    }
    mode_label = (
        "Simulation — includes local CSV evidence, no physical device"
        if any(isinstance(step, ImportCsv) and step.enabled for step in workflow.steps)
        else "Simulation — synthetic readings, no physical device"
    )
    return {
        "schema_version": "1.0",
        "id": run_id or str(uuid.uuid4()),
        "workflow": raw,
        "workflow_sha256": digest(raw),
        "engine_version": __version__,
        "environment": {"python": platform.python_version(), "platform": sys.platform},
        "mode": "simulation",
        "mode_label": mode_label,
        "fixture_hashes": profiles,
        "source_revision": source_revision,
        "seed": seed,
        "reproduction_command": reproduction_command(seed, parameters),
        "parameters": {key: parameters.get(key, param.default) for key, param in workflow.parameters.items()},
        "created_at": utc_now(),
        "state": "queued",
        "verdict": None,
        "reason_code": None,
        "steps": [],
        "samples": [],
        "events": [],
    }


def execute(result, workspace, cancel=None, persist=None, clock=None, before_step=None):
    try:
        return _execute(result, workspace, cancel, persist, clock, before_step)
    except Exception:
        result["state"] = "failed_infrastructure"
        result["verdict"] = "ERROR"
        result["reason_code"] = "INTERNAL_ERROR"
        result["message"] = "Execution could not finish. Check the local service log."
        result["finished_at"] = utc_now()
        result["events"].append(
            {
                "seq": len(result["events"]) + 1,
                "timestamp": result["finished_at"],
                "relative_ms": result["events"][-1]["relative_ms"] if result["events"] else 0,
                "run_id": result["id"],
                "type": "run_finished",
                "payload": {key: result[key] for key in ("state", "verdict", "reason_code")},
            }
        )
        logging.getLogger(__name__).exception("Run %s failed internally", result["id"])
        return result


def _execute(result, workspace, cancel, persist, clock, before_step):
    parameters = result["parameters"]
    workflow = validate(result["workflow"], parameters, workspace=workspace)
    cancel = cancel or threading.Event()
    now = clock.monotonic if clock else time.monotonic
    wait = clock.wait if clock else cancel.wait
    started = now()
    run_deadline = started + 120
    outputs = {}
    statuses = {}
    meters = {}
    result.update(state="running", started_at=utc_now())

    def elapsed():
        return round((now() - started) * 1000)

    def emit(kind, payload):
        event = dict(
            seq=len(result["events"]) + 1,
            timestamp=utc_now(),
            relative_ms=elapsed(),
            run_id=result["id"],
            type=kind,
            payload=payload,
        )
        result["events"].append(event)
        if persist:
            persist(event)

    def check(deadline):
        if cancel.is_set():
            raise ReadError("CANCELED", "Stopped by the operator.")
        if now() >= deadline:
            raise ReadError("READ_TIMEOUT", "The step or run exceeded its deadline.")

    def pause(seconds, deadline):
        check(deadline)
        if seconds:
            wait(min(seconds, deadline - now()))
        check(deadline)

    verdict = "PASS"
    emit("run_started", {"state": "running"})
    try:
        for step in workflow.steps:
            if before_step:
                before_step(step.id, emit, lambda: check(run_deadline))
            step_start = now()
            deadline = min(run_deadline, step_start + step.timeout_ms / 1000)
            entry = {"step_id": step.id, "attempt": 1, "status": "PASS", "type": step.type}
            result["steps"].append(entry)
            emit("step_started", {"step_id": step.id})
            args = step.args
            try:
                check(deadline)
                reference = getattr(args, "input", None) or getattr(args, "source", None)
                if not step.enabled:
                    entry.update(status="SKIPPED", reason_code="DISABLED", message="Step disabled.")
                elif step.when and statuses.get(step.when.check) != step.when.status:
                    entry.update(
                        status="SKIPPED",
                        reason_code="CONDITION_FALSE",
                        message=f"{step.when.check} did not return {step.when.status}.",
                    )
                elif reference and statuses.get(reference.ref.split(".")[0]) == "SKIPPED":
                    entry.update(
                        status="SKIPPED",
                        reason_code="INPUT_SKIPPED",
                        message=f"The step supplying {reference.ref} was skipped.",
                    )
                elif isinstance(step, (Measure, ImportCsv)):
                    if isinstance(step, Measure):
                        alias = step.resource
                        unit = UNITS[args.quantity]
                        if alias not in meters:
                            meter = SimulatedMeter(
                                fixture(workflow.resources[alias].fixture), result["seed"], pause, now
                            )
                            meters[alias] = meter
                            meter.open()
                        meter = meters[alias]
                        profile_hash = meter.identity["hash"]
                        synthetic = True

                        def readings(meter, args, deadline):
                            for index in range(args.count):
                                if index:
                                    pause(args.interval_ms / 1000, deadline)
                                yield meter.read_measurement(args.quantity, deadline)

                        data = readings(meter, args, deadline)
                    else:
                        alias = "csv"
                        unit = args.unit
                        path = csv_path(workspace, args.file)
                        content, profile_hash, synthetic = load_csv(path)
                        result.setdefault("csv_hashes", {})[step.id] = profile_hash
                        data = read_csv(content, args.column)
                    values = []
                    until = args.until if isinstance(step, Measure) else None
                    for value in data:
                        check(deadline)
                        if len(result["samples"]) >= MAX_SAMPLES:
                            raise ReadError("BAD_SAMPLE", "The run exceeded 10,000 samples.")
                        sample = dict(
                            run_id=result["id"],
                            step_id=step.id,
                            index=len(values),
                            value=value,
                            unit=unit,
                            synthetic=synthetic,
                            timestamp=utc_now(),
                            relative_ms=elapsed(),
                            resource=alias,
                            fixture_hash=profile_hash,
                            workflow_sha256=result["workflow_sha256"],
                            mode=result["mode"],
                        )
                        values.append(value)
                        result["samples"].append(sample)
                        emit("sample", sample)
                        if until and until.lower <= value <= until.upper:
                            entry["message"] = f"Reached the target range on reading {len(values)}."
                            break
                    else:
                        if until:
                            verdict = "FAIL"
                            entry.update(
                                status="FAIL",
                                reason_code="RANGE_NOT_REACHED",
                                message=f"No reading entered the target range after {len(values)} attempts.",
                            )
                    if not values:
                        raise ReadError("BAD_SAMPLE", "The selected source contains no readings.")
                    outputs[f"{step.id}.samples"] = (values, unit)
                    entry.update(
                        output={"count": len(values)},
                        unit=unit,
                        quantity=getattr(args, "quantity", None),
                        resource=alias,
                        fixture_hash=profile_hash,
                    )
                elif isinstance(step, Aggregate):
                    values, unit = outputs[args.input.ref]
                    value = float(signal_statistic(args, values))
                    if not math.isfinite(value):
                        raise ReadError("BAD_SAMPLE", "The statistic is outside the supported numeric range.")
                    outputs[f"{step.id}.value"] = (value, unit)
                    entry.update(output=value, unit=unit, source=args.input.ref)
                elif isinstance(step, ScaleOffset):
                    observed, unit = outputs[args.input.ref]
                    value = float(
                        Decimal(str(observed)).fma(Decimal(str(args.scale)), Decimal(str(args.offset.value)))
                    )
                    if not math.isfinite(value):
                        raise ReadError(
                            "BAD_SAMPLE", "The scaled value is outside the supported numeric range."
                        )
                    outputs[f"{step.id}.value"] = (value, unit)
                    entry.update(output=value, unit=unit, source=args.input.ref)
                elif isinstance(step, AssertRange):
                    observed, unit = outputs[args.input.ref]
                    lower, _ = bound_value(args.lower, workflow, parameters)
                    upper, _ = bound_value(args.upper, workflow, parameters)
                    passed = lower <= observed <= upper if args.inclusive else lower < observed < upper
                    entry.update(
                        output=observed,
                        unit=unit,
                        source=args.input.ref,
                        limit={"lower": lower, "upper": upper, "inclusive": args.inclusive},
                    )
                    if not passed:
                        verdict = "FAIL"
                        entry.update(
                            status="FAIL",
                            reason_code="OUT_OF_RANGE",
                            message=f"{observed:g} {unit} is outside the configured range.",
                        )
                elif isinstance(step, Wait):
                    pause(args.duration_ms / 1000, deadline)
                    entry.update(output=args.duration_ms, unit="ms")
                elif isinstance(step, Note):
                    entry["output"] = args.text
                elif isinstance(step, Annotate):
                    _, unit = outputs[args.source.ref]
                    entry.update(output={"label": args.label, "source": args.source.ref}, unit=unit)
                elif isinstance(step, Report):
                    result["report_title"] = args.title
                    entry["output"] = "Evidence generated when the run finishes."
            except ReadError as error:
                entry.update(
                    status="CANCELED" if error.code == "CANCELED" else "ERROR",
                    reason_code=error.code,
                    message=str(error),
                )
                raise
            finally:
                entry["duration_ms"] = round((now() - step_start) * 1000)
                statuses[step.id] = entry["status"]
                emit("step_finished", entry)
    except ReadError as error:
        verdict = "CANCELED" if error.code == "CANCELED" else "ERROR"
        result.update(reason_code=error.code, message=str(error))
        emit("diagnostic", {"code": error.code, "message": str(error)})
    finally:
        for meter in meters.values():
            meter.close()

    states = {"CANCELED": "canceled", "ERROR": "failed_infrastructure"}
    if verdict == "FAIL":
        result["reason_code"] = next(
            step["reason_code"] for step in result["steps"] if step["status"] == "FAIL"
        )
    result.update(
        verdict=verdict,
        state=states.get(verdict, "completed"),
        finished_at=utc_now(),
        duration_ms=elapsed(),
    )
    emit("run_finished", {key: result[key] for key in ("verdict", "state", "reason_code")})
    return result


def load_workflow(path):
    from openbench.schema import MAX_YAML_BYTES, load_yaml

    with Path(path).open("rb") as source:
        return load_yaml(source.read(MAX_YAML_BYTES + 1).decode("utf-8"))
