import asyncio
import shutil
import sys
from pathlib import Path

import pytest

mcp = pytest.importorskip("mcp")


def test_mcp_client_session():
    from mcp.client.stdio import stdio_client

    async def scenario():
        cli = shutil.which("openbench", path=str(Path(sys.executable).parent))
        async with stdio_client(mcp.StdioServerParameters(command=cli, args=["mcp"])) as streams:
            async with mcp.ClientSession(*streams) as client:
                await client.initialize()
                names = {tool.name for tool in (await client.list_tools()).tools}
                assert names == {"list_templates", "get_template", "validate_workflow", "run_simulation"}
                templates = await client.call_tool("list_templates", {})
                assert "voltage-stability" in templates.structuredContent["result"]
                template = await client.call_tool("get_template", {"template_id": "voltage-stability"})
                args = {"workflow_yaml": template.content[0].text}
                checked = await client.call_tool("validate_workflow", args)
                assert checked.structuredContent["valid"]
                invalid = await client.call_tool("validate_workflow", {"workflow_yaml": "[]"})
                assert not invalid.structuredContent["valid"]
                for parameters, verdict in [({}, "PASS"), ({"min_v": 3.35}, "FAIL")]:
                    result = await client.call_tool("run_simulation", {**args, "parameters": parameters})
                    assert result.structuredContent["verdict"] == verdict
                missing = await client.call_tool("get_template", {"template_id": "../private"})
                assert missing.isError

    asyncio.run(scenario())
