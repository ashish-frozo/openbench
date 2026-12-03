"""Build a workflow-specific native console program on the operator's target OS."""

import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from openbench.adapters import DATA, ReadError, csv_path, load_csv
from openbench.engine import load_workflow
from openbench.schema import ImportCsv, dump_yaml
from openbench.validation import validate


def project_files(workflow, workspace):
    yield "workflow.yaml", dump_yaml(workflow).encode("utf-8")
    included = set()
    for step in workflow.steps:
        if isinstance(step, ImportCsv) and step.enabled:
            name = str(csv_path(None, step.args.file))
            if name not in included:
                try:
                    data, _, _ = load_csv(csv_path(workspace, name))
                except ReadError as exc:
                    raise ValueError(f"Cannot package {name}: {exc}") from exc
                yield name, data
                included.add(name)


def source_bundle(raw, workspace):
    workflow = validate(raw, workspace=workspace)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in project_files(workflow, workspace):
            archive.writestr(name, data)
    return buffer.getvalue()


def build_operator(source: Path, output: Path) -> Path:
    workflow = validate(load_workflow(source), workspace=source.parent)
    if importlib.util.find_spec("PyInstaller") is None:
        raise ValueError("Install the operator-build extra to build a native program.")
    output.mkdir(parents=True, exist_ok=True)
    filename = workflow.id + (".exe" if os.name == "nt" else "")
    target = output / filename
    if target.exists():
        raise ValueError("An operator program already exists at the destination.")
    with tempfile.TemporaryDirectory(prefix="openbench-build-") as temp:
        root = Path(temp)
        project = root / "project"
        project.mkdir()
        for name, data in project_files(workflow, source.parent):
            dest = project / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        entry = root / "entry.py"
        entry.write_text("from openbench.services.operator_runtime import main\nmain()\n", encoding="utf-8")
        cmd = [
            sys.executable,
            "-m",
            "PyInstaller",
            "--onefile",
            "--log-level",
            "WARN",
            "--name",
            workflow.id,
            "--paths",
            str(DATA.parents[1]),
            "--add-data",
            f"{project}:project",
            "--add-data",
            f"{DATA}:openbench/data",
            str(entry),
        ]
        subprocess.run(cmd, cwd=root, check=True)
        # Publish only the completed executable, without replacing an existing file.
        with tempfile.NamedTemporaryFile(dir=output, delete=False) as staging:
            path = Path(staging.name)
        try:
            shutil.copy2(root / "dist" / filename, path)
            os.link(path, target)
        finally:
            path.unlink(missing_ok=True)
    return target


def build_macos_installer(source: Path, output: Path) -> Path:
    """Package the same frozen workflow used by build-operator for /usr/local/bin."""
    if sys.platform != "darwin" or not shutil.which("pkgbuild"):
        raise ValueError("Building a macOS installer requires macOS and pkgbuild.")
    from openbench import __version__

    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        staging = Path(temp)
        binary = build_operator(source, staging / "payload")
        package = staging / (binary.name + ".pkg")
        subprocess.run(
            [
                "pkgbuild",
                "--root",
                str(binary.parent),
                "--identifier",
                f"org.openbench.operator.{binary.name}",
                "--version",
                __version__,
                "--install-location",
                "/usr/local/bin",
                str(package),
            ],
            check=True,
        )
        destination = output / package.name
        os.link(package, destination)
        return destination


def build_operator_library(source: Path, output: Path) -> Path:
    """Publish a C-callable shared library and its frozen operator as a directory."""
    if sys.platform not in ("darwin", "linux") or not shutil.which("cc"):
        raise ValueError("Building an operator library requires macOS or Linux with a C compiler.")
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        root = Path(temp)
        bundle = root / "bundle"
        binary = build_operator(source, bundle)
        target = output / (binary.name + "-library")
        binary.rename(bundle / "operator")
        library = bundle / ("libopenbench.dylib" if sys.platform == "darwin" else "libopenbench.so")
        subprocess.run(
            [
                "cc",
                "-O2",
                "-fPIC",
                "-shared",
                str(Path(__file__).with_name("operator_library.c")),
                "-o",
                str(library),
                "-ldl",
            ],
            check=True,
        )
        (bundle / "openbench.h").write_text(
            '#ifdef __cplusplus\nextern "C"\n#endif\nint openbench_run(const char *output_directory, int seed);\n'
        )
        if target.exists():
            raise ValueError(f"Choose a fresh library destination: {target}")
        bundle.rename(target)
        return target / library.name
