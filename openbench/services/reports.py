"""Portable evidence rendered exclusively from a stored run snapshot."""

import csv
import hashlib
import html
import io
import json
import os
import re
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from openbench.engine import reproduction_command

ARTIFACTS = ("run.json", "samples.csv", "report.html", "report.docx", "junit.xml", "manifest.json")
SAMPLE_FIELDS = (
    "run_id",
    "step_id",
    "index",
    "timestamp",
    "relative_ms",
    "value",
    "unit",
    "synthetic",
    "resource",
    "fixture_hash",
    "workflow_sha256",
    "mode",
)


def atomic_write(path, data):
    path = Path(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def json_bytes(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def csv_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def junit(run):
    suite = ET.Element("testsuite", name="OpenBench Simulation", id=run["id"])
    categories = {"FAIL": "failure", "ERROR": "error", "CANCELED": "skipped", "SKIPPED": "skipped"}
    rows = list(run["steps"])
    if run["verdict"] in ("ERROR", "CANCELED") and not any(s["status"] == run["verdict"] for s in rows):
        rows.append({"step_id": "execution", "status": run["verdict"], "message": run.get("message", "")})
    for row in rows:
        test = ET.SubElement(
            suite,
            "testcase",
            classname=run["workflow"]["id"],
            name=row["step_id"],
            time=str(row.get("duration_ms", 0) / 1000),
        )
        category = categories.get(row["status"])
        if category:
            ET.SubElement(test, category, message=row.get("message", row["status"])).text = row.get(
                "reason_code", ""
            )
    suite.set("tests", str(len(rows)))
    for category in set(categories.values()):
        suite.set(
            {"failure": "failures", "error": "errors", "skipped": "skipped"}[category],
            str(len(suite.findall(f"./testcase/{category}"))),
        )
    return ET.tostring(suite, encoding="utf-8", xml_declaration=True)


def csv_source_lines(run):
    counts = Counter(sample["step_id"] for sample in run["samples"])
    for step in run["workflow"]["steps"]:
        if step["type"] == "import_csv" and counts[step["id"]]:
            args = step["args"]
            name = args.get("source_name") or args["file"]
            count = counts[step["id"]]
            yield f"CSV replay · {name} · {args['column']} · {count} {'reading' if count == 1 else 'readings'}"


def html_report(run):
    def esc(value):
        return html.escape("" if value is None else str(value))

    rows = "".join(
        "<tr>"
        + "".join(
            f"<td>{esc(value)}</td>"
            for value in (
                step["step_id"],
                step["status"],
                step.get("output"),
                step.get("unit"),
                step.get("limit"),
                step.get("message"),
            )
        )
        + "</tr>"
        for step in run["steps"]
    )
    charts = []
    for step in dict.fromkeys(sample["step_id"] for sample in run["samples"]):
        samples = [sample for sample in run["samples"] if sample["step_id"] == step]
        values = [sample["value"] for sample in samples]
        low, high = min(values), max(values)
        selected = range(0, len(values), max(1, len(values) // 250))
        scale = max(abs(low), abs(high), 1.0)
        normalized = high / scale - low / scale
        points = " ".join(
            f"{20 + 560 * index / max(1, len(values) - 1):.1f},"
            f"{(180 - (140 * (values[index] / scale - low / scale) / normalized) if normalized else 100):.1f}"
            for index in selected
        )
        charts.append(
            f"<figure><figcaption>{esc(step)} · sample index · {len(values)} samples · "
            f"{low:g}–{high:g} {esc(samples[0]['unit'])}</figcaption>"
            '<svg viewBox="0 0 600 200" role="img" aria-label="Measurement values by sample index">'
            '<path d="M20 30V180H580" fill="none" stroke="currentColor"/>'
            f'<polyline points="{points}" fill="none" stroke="#176e67" stroke-width="3"/></svg></figure>'
        )
    title = run.get("report_title") or run["workflow"]["name"]
    command = run.get("reproduction_command") or reproduction_command(
        run["seed"],
        {
            key: value
            for key, value in run["parameters"].items()
            if run["workflow"]["parameters"][key]["default"] != value
        },
    )
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{esc(title)} · OpenBench</title>
<style>
:root{{color-scheme:light dark}}body{{font:16px system-ui;max-width:70rem;margin:auto;padding:2rem}}
table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:.6rem;border-bottom:1px solid #888}}
code{{overflow-wrap:anywhere}}svg{{display:block;max-width:45rem;width:100%}}figure{{margin:1em 0}}
@media print{{body{{background:white;color:black}}}}
</style>
<h1>{esc(title)}</h1><p>{esc(run["mode_label"])}</p>
<h2>{esc(run["verdict"])}</h2>{"".join(f"<p>{esc(line)}</p>" for line in csv_source_lines(run))}<p>{esc(run.get("message"))}</p>
<dl><dt>Run</dt><dd><code>{esc(run["id"])}</code></dd>
<dt>Workflow revision</dt><dd><code>{esc(run["workflow_sha256"])}</code></dd>
<dt>Fixtures</dt><dd><code>{esc(run["fixture_hashes"])}</code></dd>
<dt>CSV source hashes</dt><dd><code>{esc(run.get("csv_hashes", {}))}</code></dd>
<dt>Parameters</dt><dd><code>{esc(run["parameters"])}</code></dd>
<dt>Version and environment</dt><dd>{esc(run["engine_version"])} · {esc(run["environment"])}</dd>
<dt>Source revision</dt><dd>{esc(run.get("source_revision"))}</dd>
<dt>Started</dt><dd>{esc(run.get("started_at"))}</dd>
<dt>Finished</dt><dd>{esc(run.get("finished_at"))}</dd>
<dt>Reproduce with the same workflow and parameter values</dt><dd><code>{esc(command)}</code></dd></dl>
<h2>Step results</h2><table><thead>
<tr><th>Step</th><th>Status</th><th>Output</th><th>Unit</th><th>Limit</th><th>Details</th></tr>
</thead><tbody>{rows}</tbody></table>
<h2>Measurements</h2>{"".join(charts) or "<p>No samples recorded.</p>"}
<h2>Artifacts</h2><ul>{"".join(f"<li>{name}</li>" for name in ARTIFACTS)}</ul></html>
"""


def word_report(run):
    word = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    document = ET.Element("w:document", {"xmlns:w": word})
    body = ET.SubElement(document, "w:body")

    def paragraph(parent, value, bold=False):
        content = ET.SubElement(ET.SubElement(parent, "w:p"), "w:r")
        if bold:
            ET.SubElement(ET.SubElement(content, "w:rPr"), "w:b")
        # Imported text may include characters outside the XML 1.0 character set.
        ET.SubElement(content, "w:t").text = re.sub(
            r"[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "�", str(value)
        )

    paragraph(body, run.get("report_title") or run["workflow"]["name"], bold=True)
    paragraph(body, f"{run['verdict']} · {run['mode_label']}")
    for line in csv_source_lines(run):
        paragraph(body, line)
    paragraph(body, f"Run {run['id']}")
    paragraph(body, f"Workflow revision {run['workflow_sha256']}")
    if run.get("message"):
        paragraph(body, run["message"])

    table = ET.SubElement(body, "w:tbl")
    columns = ("step_id", "status", "output", "unit", "message")
    grid = ET.SubElement(table, "w:tblGrid")
    headings = ET.SubElement(table, "w:tr")
    for label in ("Step", "Status", "Output", "Unit", "Details"):
        ET.SubElement(grid, "w:gridCol")
        paragraph(ET.SubElement(headings, "w:tc"), label, bold=True)
    for step in run["steps"]:
        row = ET.SubElement(table, "w:tr")
        for field in columns:
            value = step.get(field)
            paragraph(ET.SubElement(row, "w:tc"), "" if value is None else value)

    buffer = io.BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as package:
        package.writestr(
            "[Content_Types].xml",
            (
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                'wordprocessingml.document.main+xml"/></Types>'
            ),
        )
        package.writestr(
            "_rels/.rels",
            (
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                'relationships/officeDocument" Target="word/document.xml"/></Relationships>'
            ),
        )
        package.writestr("word/document.xml", ET.tostring(document, encoding="utf-8", xml_declaration=True))
    return buffer.getvalue()


def generate(run, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    samples = io.StringIO()
    writer = csv.DictWriter(samples, SAMPLE_FIELDS, lineterminator="\n")
    writer.writeheader()
    for sample in run["samples"]:
        writer.writerow({field: csv_cell(sample.get(field)) for field in SAMPLE_FIELDS})

    payloads = {
        "run.json": json_bytes(run),
        "samples.csv": samples.getvalue().encode(),
        "report.html": html_report(run).encode(),
        "report.docx": word_report(run),
        "junit.xml": junit(run),
    }
    manifest = {
        "schema_version": "1.0",
        "run_id": run["id"],
        "artifacts": {
            name: {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
            for name, data in payloads.items()
        },
    }
    for name, data in payloads.items():
        atomic_write(directory / name, data)
    atomic_write(directory / "manifest.json", json_bytes(manifest))
    return manifest
