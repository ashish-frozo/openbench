"""Local simulated instruments and explicitly selected CSV sources."""

import csv
import hashlib
import io
import json
import math
import re
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Protocol

from openbench.schema import digest, load_yaml

DATA = Path(__file__).resolve().parents[1] / "data"
TEMPLATE_IDS = ("voltage-stability", "temperature-csv", "repeated-resistance")
FIXTURE_IDS = ("voltage-normal-v1", "voltage-low-v1", "voltage-timeout-v1", "voltage-bad-v1", "resistance-v1")
CSV_LIMIT = 1_000_000
MAX_SAMPLES = 10_000
DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


class ReadError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Meter(Protocol):
    @property
    def identity(self) -> dict: ...
    def open(self) -> None: ...
    def read_measurement(self, quantity: str, deadline: float) -> float: ...
    def close(self) -> None: ...


def template(name):
    if name not in TEMPLATE_IDS:
        raise ValueError("Unknown built-in template.")
    return load_yaml((DATA / "templates" / f"{name}.yaml").read_text(encoding="utf-8"))


def fixture(name):
    if name not in FIXTURE_IDS:
        raise ValueError("Unknown built-in fixture.")
    return json.loads((DATA / "fixtures" / f"{name}.json").read_text(encoding="utf-8"))


def profile_digest(profile):
    # A broken fixture still needs an identity so the run can record BAD_SAMPLE.
    try:
        return digest(profile)
    except ValueError:
        data = json.dumps(profile, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(data).hexdigest()


def csv_path(workspace, name):
    relative = PurePosixPath(name)
    if (
        relative.is_absolute()
        or PureWindowsPath(name).drive
        or "\\" in name
        or ".." in relative.parts
        or ":" in name
    ):
        raise ValueError("Choose a CSV file inside the project workspace.")
    if relative.suffix.lower() != ".csv":
        raise ValueError("Select a .csv file.")
    if workspace is None:
        return relative
    root = Path(workspace).resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Choose a CSV file inside the project workspace.")
    return path


def load_csv(path):
    try:
        if not path.is_file():
            raise ReadError("DEVICE_UNAVAILABLE", "Selected CSV file is unavailable.")
        with path.open("rb") as source:
            content = source.read(CSV_LIMIT + 1)
        if len(content) > CSV_LIMIT:
            raise ReadError("BAD_SAMPLE", "CSV exceeds 1 MB.")
        return (
            content,
            hashlib.sha256(content).hexdigest(),
            content == (DATA / "temperature.csv").read_bytes(),
        )
    except OSError as exc:
        raise ReadError("BAD_SAMPLE", "Could not read the selected UTF-8 CSV.") from exc


def inspect_csv(content):
    if len(content) > CSV_LIMIT:
        raise ValueError("CSV exceeds 1 MB.")
    try:
        reader = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        header = next(reader, [])
        if (
            not header
            or len(header) > 256
            or len(set(header)) != len(header)
            or any(not cell.strip() or len(cell) > 120 or not cell.isprintable() for cell in header)
        ):
            raise ValueError("Use 1–256 unique, nonempty CSV column headings of at most 120 characters.")
        candidates = set(range(len(header)))
        preview = []
        count = 0
        for count, row in enumerate(reader, start=1):
            if count > MAX_SAMPLES or len(row) != len(header):
                raise ValueError(f"CSV row {count + 1} exceeds the row cap or has the wrong width.")
            if count <= 5:
                preview.append([cell[:120] for cell in row])
            for index in tuple(candidates):
                value = row[index].strip()
                if not DECIMAL.fullmatch(value) or not math.isfinite(float(value)):
                    candidates.remove(index)
    except (UnicodeError, csv.Error) as exc:
        raise ValueError("Choose a well-formed UTF-8 CSV file.") from exc
    if not count or not candidates:
        raise ValueError("The CSV needs a data row and a column containing only finite decimal values.")
    return {
        "row_count": count,
        "columns": header,
        "numeric_columns": [name for index, name in enumerate(header) if index in candidates],
        "preview": preview,
    }


def read_csv(content, column):
    try:
        reader = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        header = next(reader, [])
        if not header or len(set(header)) != len(header) or column not in header:
            raise ReadError("BAD_SAMPLE", "CSV must have unique headers including the selected column.")
        index = header.index(column)
        for count, row in enumerate(reader, start=1):
            if count > MAX_SAMPLES or len(row) != len(header):
                raise ReadError(
                    "BAD_SAMPLE", f"CSV row {count + 1} exceeds the row cap or has the wrong width."
                )
            value = row[index].strip()
            if not DECIMAL.fullmatch(value) or not math.isfinite(float(value)):
                raise ReadError("BAD_SAMPLE", f"CSV row {count + 1} needs a finite decimal using a period.")
            yield float(value)
    except (OSError, UnicodeError, csv.Error) as exc:
        raise ReadError("BAD_SAMPLE", "Could not read the selected UTF-8 CSV.") from exc


class SimulatedMeter:
    def __init__(self, profile, seed, pause, now):
        self.profile = profile
        self.seed = seed
        self.pause = pause
        self.now = now
        self.index = 0
        self.opened = False

    @property
    def identity(self):
        return {
            "id": self.profile["id"],
            "hash": profile_digest(self.profile),
            "mode": "simulation",
            "unit": self.profile["unit"],
        }

    def open(self):
        self.opened = True

    def read_measurement(self, quantity, deadline):
        if not self.opened:
            raise ReadError("DEVICE_UNAVAILABLE", "The simulator session is closed.")
        if self.profile.get("error") == "READ_TIMEOUT":
            self.pause(max(0, deadline - self.now()), deadline)
            raise ReadError("READ_TIMEOUT", "The simulator fixture exceeded the measurement deadline.")
        self.pause(self.profile.get("delay_ms", 0) / 1000, deadline)
        values = self.profile.get("values")
        if not isinstance(values, list) or not values:
            raise ReadError("BAD_SAMPLE", "The simulator fixture contains no readings.")
        offset = (self.seed - self.profile["seed"]) % len(values)
        value = values[(self.index + offset) % len(values)]
        self.index += 1
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ReadError("BAD_SAMPLE", "The simulator fixture returned an invalid reading.")
        return float(value)

    def close(self):
        self.opened = False
