import io
from zipfile import ZipFile

import pytest

from openbench.adapters import template
from openbench.schema import load_yaml
from openbench.services.operator import source_bundle


def test_bundle_contains_only_referenced_data(tmp_path):
    raw = template("temperature-csv")
    data = b"temperature\n21\n"
    (tmp_path / "temperature.csv").write_bytes(data)
    (tmp_path / "other.csv").write_bytes(b"private")
    with ZipFile(io.BytesIO(source_bundle(raw, tmp_path))) as archive:
        assert sorted(archive.namelist()) == ["temperature.csv", "workflow.yaml"]
        assert load_yaml(archive.read("workflow.yaml").decode())["id"] == raw["id"]
        assert archive.read("temperature.csv") == data
    (tmp_path / "temperature.csv").unlink()
    with pytest.raises(ValueError, match="Cannot package"):
        source_bundle(raw, tmp_path)
