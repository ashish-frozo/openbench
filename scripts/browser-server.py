"""Disposable workspace for the production-bundle browser tests."""

import tempfile

import uvicorn

from openbench.api import create_app

with tempfile.TemporaryDirectory(prefix="openbench-browser-") as workspace:
    uvicorn.run(create_app(workspace, 8787), host="127.0.0.1", port=8787, proxy_headers=False)
