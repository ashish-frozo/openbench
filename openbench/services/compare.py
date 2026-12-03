"""Compare candidate evidence with an operator-selected baseline."""

from openbench.schema import digest


def measurement_definition(run):
    return [
        {
            "id": step["id"],
            "type": step["type"],
            "resource": step.get("resource"),
            "args": {key: value for key, value in step["args"].items() if key != "source_name"},
            "when": step.get("when"),
        }
        for step in run["workflow"]["steps"]
        if step.get("enabled", True)
        and step["type"] in ("measure", "import_csv", "aggregate", "scale_offset")
    ]


def compare(baseline, candidate):
    changes = []
    fields = {
        "workflow_sha256": "Workflow revision",
        "mode": "Device mode",
        "fixture_hashes": "Fixture profile",
        "csv_hashes": "Selected CSV values",
        "parameters": "Parameters",
        "seed": "Fixture seed",
        "source_revision": "Source revision",
    }
    incomparable = {"mode", "fixture_hashes", "csv_hashes", "seed"}
    comparable = True
    for key, label in fields.items():
        if baseline.get(key) != candidate.get(key):
            changes.append({"field": label, "baseline": baseline.get(key), "candidate": candidate.get(key)})
            comparable = comparable and key not in incomparable
    prior_definition, next_definition = measurement_definition(baseline), measurement_definition(candidate)
    if digest(prior_definition) != digest(next_definition):
        comparable = False
        changes.append(
            {"field": "Measurement definition", "baseline": prior_definition, "candidate": next_definition}
        )

    previous = {step["step_id"]: step for step in baseline["steps"]}
    current = {step["step_id"]: step for step in candidate["steps"]}
    rows = []
    for step_id in previous.keys() | current.keys():
        left, right = previous.get(step_id, {}), current.get(step_id, {})
        old, new = left.get("output"), right.get("output")
        match = left.get("unit") == right.get("unit") and left.get("quantity") == right.get("quantity")
        if left and right and not match:
            comparable = False
            changes.append(
                {
                    "field": f"Units or quantity for {step_id}",
                    "baseline": left.get("unit"),
                    "candidate": right.get("unit"),
                }
            )
        numeric = all(type(value) in (int, float) for value in (old, new))
        delta = new - old if match and numeric else None
        rows.append(
            dict(
                step_id=step_id,
                baseline=old,
                candidate=new,
                unit=right.get("unit", left.get("unit")),
                baseline_status=left.get("status"),
                candidate_status=right.get("status"),
                absolute_delta=delta,
                relative_delta=delta / old if delta is not None and old else None,
                baseline_limit=left.get("limit"),
                candidate_limit=right.get("limit"),
            )
        )
    if not comparable:
        for row in rows:
            row.update(absolute_delta=None, relative_delta=None)
    return dict(
        comparable=comparable,
        changes=changes,
        baseline_id=baseline["id"],
        candidate_id=candidate["id"],
        baseline_verdict=baseline["verdict"],
        candidate_verdict=candidate["verdict"],
        steps=sorted(rows, key=lambda row: row["step_id"]),
    )
