"""Verify the installed wheel carries a runnable offline UI and starter data."""

import json
import os
import tempfile
import time
from pathlib import Path
from subprocess import DEVNULL, Popen, run
from sys import executable
from urllib.error import URLError
from urllib.request import urlopen

from openbench import __version__

port = 8793
base = f"http://127.0.0.1:{port}"
with tempfile.TemporaryDirectory(prefix="openbench-wheel-") as folder:
    workspace = Path(folder)
    cli = Path(executable).with_name("openbench.exe" if os.name == "nt" else "openbench")
    with Popen(
        [str(cli), "serve", "--workspace", folder, "--port", str(port)], stdout=DEVNULL, stderr=DEVNULL
    ) as server:
        try:
            end = time.monotonic() + 10
            while time.monotonic() < end:
                if server.poll() is not None:
                    raise RuntimeError("The installed service exited during startup.")
                try:
                    with urlopen(base + "/api/health", timeout=1) as health:
                        data = json.load(health)
                    break
                except URLError:
                    time.sleep(0.05)
            else:
                raise RuntimeError("The installed service did not become ready.")
            assert data == {"version": __version__, "ready": True}
            with urlopen(base, timeout=2) as page:
                markup = page.read().decode("utf-8")
            assert "<title>OpenBench</title>" in markup and "/assets/" in markup
            entry = markup.split('src="/assets/', 1)[1].split('"', 1)[0]
            with urlopen(base + "/assets/" + entry, timeout=2) as asset:
                assert len(asset.read()) > 10_000
            run([str(cli), "demo", "--out", str(workspace / "demo")], check=True)
            evidence = json.loads((workspace / "demo" / "artifacts" / "run.json").read_bytes())
            assert evidence["verdict"] == "PASS" and evidence["steps"][1]["output"] == 3.3
        finally:
            server.terminate()
            server.wait(timeout=8)
print(f"OpenBench {__version__} wheel serves bundled assets and runs the simulator demo.")
