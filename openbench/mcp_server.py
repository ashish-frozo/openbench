"""Local MCP tools for the OpenBench simulator."""

import threading
from pathlib import Path
from typing import Any

import anyio
from mcp.server.fastmcp import FastMCP

from openbench.adapters import TEMPLATE_IDS, template
from openbench.engine import execute, prepare
from openbench.schema import load_yaml
from openbench.validation import WorkflowError, validate


def create_server(workspace: Path) -> FastMCP:
    server = FastMCP("OpenBench")

    @server.tool()
    def list_templates() -> list[str]:
        """List the built-in measurement workflow IDs."""
        return list(TEMPLATE_IDS)

    @server.tool()
    def get_template(template_id: str) -> str:
        """Return editable workflow YAML for a built-in template."""
        from openbench.schema import dump_yaml

        return dump_yaml(validate(template(template_id)))

    @server.tool()
    def validate_workflow(workflow_yaml: str) -> dict[str, Any]:
        """Check a workflow's structure, references, units and bounds before running it."""
        try:
            workflow = validate(load_yaml(workflow_yaml), workspace=workspace)
        except WorkflowError as exc:
            return {"valid": False, "errors": exc.issues}
        except ValueError as exc:
            return {"valid": False, "errors": [{"message": str(exc)}]}
        return {"valid": True, "workflow_id": workflow.id}

    @server.tool()
    async def run_simulation(
        workflow_yaml: str, parameters: dict[str, float] | None = None, seed: int = 42
    ) -> dict[str, Any]:
        """Run workflow YAML in simulation and return the verdict and per-step evidence."""
        result = prepare(load_yaml(workflow_yaml), workspace, parameters or {}, seed)
        cancel = threading.Event()
        try:
            await anyio.to_thread.run_sync(execute, result, workspace, cancel, abandon_on_cancel=True)
        finally:
            cancel.set()
        return {
            key: result.get(key)
            for key in (
                "id",
                "workflow_sha256",
                "mode_label",
                "seed",
                "parameters",
                "verdict",
                "reason_code",
                "steps",
            )
        }

    return server
