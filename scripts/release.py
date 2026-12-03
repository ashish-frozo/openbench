"""Assemble a local release bundle after building the browser and Python distributions."""

import hashlib
import shutil
from pathlib import Path

from openbench import __version__

root = Path(__file__).resolve().parents[1]
dist = root / "dist"
wheel = dist / f"openbench-{__version__}-py3-none-any.whl"
source = dist / f"openbench-{__version__}.tar.gz"
bundle = dist / f"openbench-{__version__}-local"
bundle.mkdir()
for path in (
    wheel,
    source,
    root / "README.md",
    root / "CONTRIBUTING.md",
    root / "SECURITY.md",
    root / "LICENSE",
    root / "NOTICE",
    root / "THIRD_PARTY_NOTICES.md",
    root / "IMPLEMENTATION_STATUS.md",
):
    shutil.copy2(path, bundle / path.name)
shutil.copytree(root / "examples", bundle / "examples")
shutil.copytree(root / "docs", bundle / "docs")
shutil.copytree(root / "tests", bundle / "tests", ignore=shutil.ignore_patterns("__pycache__"))
shutil.copytree(root / ".github", bundle / ".github")
files = sorted(path for path in bundle.rglob("*") if path.is_file())
(bundle / "SHA256SUMS").write_text(
    "".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(bundle).as_posix()}\n"
        for path in files
    ),
    encoding="utf-8",
)
archive = Path(shutil.make_archive(str(bundle), "zip", dist, bundle.name))
archive.with_suffix(".zip.sha256").write_text(
    f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n",
    encoding="utf-8",
)
print(archive)
