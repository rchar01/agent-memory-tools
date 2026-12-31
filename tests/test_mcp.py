"""Exercise the real CLI and database across independent MCP subprocesses."""

import asyncio
import json
import sys
from pathlib import Path

import mcp as sdk
import pytest

from agent_memory_tools.maintenance import initialize, verify
from agent_memory_tools.store import MemoryStore


def test_official_client_and_store(tmp_path):
    db = tmp_path / "memory.db"
    initialize(db)
    other = MemoryStore(db, "private")
    other.remember(id="db-tests", summary="Private Redis tests.")
    other.remember(id="shared", summary="Redis contract.", related_projects=["app"])

    def open_session(*flags):
        parameters = sdk.StdioServerParameters(
            command=sys.executable,
            args=[
                "-B", "-m", "agent_memory_tools.cli", "--db", str(db), "serve",
                "--project", "app", "--workspace", str(tmp_path), *flags,
            ],
            env={"PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")},
            cwd=tmp_path,
        )
        return sdk.Client(parameters, read_timeout_seconds=10)

    async def call(client, name, args):
        result = await client.call_tool(name, args)
        assert not result.is_error
        block, = result.content
        assert block.type == "text"
        assert len(block.text) <= 2000
        return json.loads(block.text)

    async def exercise():
        async with open_session("--allow-writes") as client:
            assert client.protocol_version == "2026-07-28"
            listing = await client.list_tools()
            assert {tool.name for tool in listing.tools} == {"recall", "remember", "update", "archive"}
            args = {"id": "db-tests", "summary": "Use Redis.", "files": ["src/a_b.py"]}
            assert (await call(client, "remember", args))["revision"] == 1
            result = await client.call_tool("remember", {**args, "project": "private"})
            assert result.is_error
            assert "private" not in result.content[0].text
            result = await client.call_tool("update", {"id": "db-tests", "expected_revision": 9, "notes": "x"})
            assert result.is_error and "revision" in result.content[0].text
        async with open_session() as reader:
            assert [tool.name for tool in (await reader.list_tools()).tools] == ["recall"]
            with pytest.raises(sdk.MCPError) as denied:
                await reader.call_tool("remember", {"id": "blocked", "summary": "Read only."})
            assert denied.value.code == -32602
            assert await call(reader, "recall", {"id": "blocked"}) == {"memories": []}
            hit, = (await call(reader, "recall", {"query": "Redis", "include_related": True}))["memories"]
            assert hit["summary"] == "Use Redis."
            assert hit["project"] == "app"
            assert (await call(reader, "recall", {"query": "src/a-b.py"})) == {"memories": []}
        async with open_session("--allow-writes", "--allow-related", "private") as client:
            assert await call(client, "recall", {"id": "shared"}) == {"memories": []}
            result = await call(client, "recall", {"query": "Redis", "include_related": True})
            assert {(m["project"], m["id"]) for m in result["memories"]} == {
                ("app", "db-tests"), ("private", "shared"),
            }
            change = {"id": "db-tests", "expected_revision": 1, "summary": "Use fixtures."}
            assert (await call(client, "update", change))["revision"] == 2
            archive = {"id": "db-tests", "expected_revision": 2, "reason": "In docs."}
            assert (await call(client, "archive", archive))["status"] == "archived"
            assert (await call(client, "recall", {"id": "db-tests"})) == {"memories": []}

    asyncio.run(exercise())
    assert verify(db) == {"ok": True, "memories": 3, "active": 2, "previous_revisions": 2}
