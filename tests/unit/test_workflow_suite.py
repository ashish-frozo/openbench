import json
from pathlib import Path

from typer.testing import CliRunner

from openbench.cli import app

EXAMPLE = Path(__file__).resolve().parents[2] / "examples/voltage-stability"


def run_suite(path):
    return CliRunner().invoke(app, ["test", str(EXAMPLE / "workflow.yaml"), str(path), "--json"])


def test_nominal_failure_and_timeout_examples():
    result = run_suite(EXAMPLE / "tests.yaml")
    assert result.exit_code == 0, result.output
    rows = json.loads(result.stdout)
    assert [row["verdict"] for row in rows] == ["PASS", "FAIL", "ERROR"]
    assert all(not row["failures"] for row in rows)


def test_mismatches_and_invalid_fixture_binding(tmp_path):
    suite = tmp_path / "suite.yaml"
    suite.write_text(
        "cases:\n  tight:\n    parameters: {max_v: 3.25}\n    verdict: PASS\n"
        "    steps:\n      limits: {status: PASS}\n      mean: {status: PASS, value: 0}\n"
    )
    result = run_suite(suite)
    assert result.exit_code == 1
    assert len(json.loads(result.stdout)[0]["failures"]) == 3
    suite.write_text("cases: {bad: {verdict: PASS, fixtures: {missing: voltage-normal-v1}}}")
    result = run_suite(suite)
    assert result.exit_code == 2
    assert "unknown resource" in json.loads(result.stdout)["errors"][0]["message"]
