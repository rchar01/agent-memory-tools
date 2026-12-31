import asyncio
import json
import select
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from queue import Queue
from threading import Event

import mcp as sdk
import pytest

from agent_memory_tools.maintenance import initialize
from agent_memory_tools.mcp_server import _messages, _run

VERSION = "2026-07-28"
PROTOCOL = "io.modelcontextprotocol/protocolVersion"
CAPABILITIES = "io.modelcontextprotocol/clientCapabilities"
META = {PROTOCOL: VERSION, CAPABILITIES: {}}
TOOLS = {
    "echo": {
        "name": "echo",
        "description": "Echo a message",
        "inputSchema": {
            "type": "object",
            "properties": {"message": {"type": "string"}},
            "additionalProperties": False,
        },
    },
}


def request(request_id, method="tools/list", **params):
    return {"jsonrpc": "2.0", "id": request_id, "method": method, "params": {"_meta": META, **params}}


def cancel(request_id):
    return {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": request_id}}


def unexpected_call(*args):
    pytest.fail("Unexpected tool invocation")


def exchange(*messages, call=unexpected_call, stream=BytesIO, output=BytesIO):
    wire = b"".join(m if isinstance(m, bytes) else json.dumps(m).encode() + b"\n" for m in messages)
    sink = output()
    _run(_messages(stream(wire)), lambda data, _: sink.write(data), TOOLS, call)
    return [json.loads(line) for line in sink.getvalue().splitlines()]


def test_discovery_and_listing():
    discovery, listing = exchange(request(0, "server/discover"), request("list"))
    assert discovery["id"] == 0
    assert discovery["result"]["supportedVersions"] == [VERSION]
    assert discovery["result"]["capabilities"] == {"tools": {}}
    assert listing["id"] == "list"
    assert listing["result"]["tools"] == list(TOOLS.values())
    for reply in discovery, listing:
        assert reply["jsonrpc"] == "2.0"
        result = reply["result"]
        assert result["resultType"] == "complete"
        assert result["cacheScope"] == "private"
        assert result["ttlMs"] == 0
        assert result["_meta"]["io.modelcontextprotocol/serverInfo"]["version"]


def test_stateless_call_returns_one_compact_json_block():
    def echo(name, arguments):
        print("incidental output")
        return {name: arguments}

    args = {"message": "héllo\nworld"}
    first, second = exchange(
        request("", "tools/call", name="echo", arguments=args),
        request(0, "tools/call", name="echo"), call=echo,
    )
    assert first["id"] == ""
    result = first["result"]
    assert result["content"] == [{"type": "text", "text": '{"echo":{"message":"héllo\\nworld"}}'}]
    assert "structuredContent" not in result
    assert result["resultType"] == "complete"
    assert result["isError"] is False
    assert second["id"] == 0
    assert json.loads(second["result"]["content"][0]["text"]) == {"echo": {}}


def test_only_the_modern_revision_is_supported():
    old = "2025-11-25"
    legacy = {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": old}}
    replies = exchange(
        legacy, request(1, "server/discover", _meta={**META, PROTOCOL: old}),
        request(2, "tools/call", _meta={**META, PROTOCOL: old}, name="echo"), request(3, "ping"),
    )
    assert [r["id"] for r in replies] == [0, 1, 2, 3]
    for reply in replies[:3]:
        assert reply["error"]["code"] == -32022
        assert reply["error"]["data"] == {"requested": old, "supported": [VERSION]}
    assert replies[3]["error"]["code"] == -32601


@pytest.mark.parametrize("params", [
    {"_meta": None},
    {"_meta": {PROTOCOL: VERSION}},
    {"_meta": {CAPABILITIES: {}}},
    {"_meta": {**META, PROTOCOL: 123}},
    {"_meta": {**META, CAPABILITIES: []}},
    {"_meta": {**META, "io.modelcontextprotocol/clientInfo": {"name": "missing version"}}},
    {"name": "unlisted"},
    {"name": 1},
    {"arguments": []},
    {"arguments": None},
])
def test_invalid_params_and_unlisted_tools_never_dispatch(params):
    message = request(0, "tools/call", **{"name": "echo", **params})
    reply, = exchange(message)
    assert reply["id"] == 0
    assert reply["error"]["code"] == -32602


def test_bad_envelopes_do_not_become_notifications_or_calls():
    call = request("valid", "tools/call", name="echo")
    replies = exchange(
        [], {}, *(dict(call, id=i) for i in [None, False, 1.0, {}]),
        dict(call, jsonrpc="1.0", id=0), dict(call, result={}), dict(call, params=[]),
    )
    assert [r["id"] for r in replies] == [None] * 6 + [0, "valid", "valid"]
    assert all(r["error"]["code"] == -32600 for r in replies)


def test_ambiguous_json_does_not_dispatch():
    line = json.dumps(request(0, "tools/call", name="echo", arguments={"message": "a"}))
    line = line.replace('"message": "a"', '"message":"b","message":"a"')
    reply, = exchange(line.encode() + b"\n")
    assert reply["error"]["code"] == -32700


def test_bad_frames_are_bounded_and_do_not_desynchronize_stream():
    limit = 64 * 1024
    tail = json.dumps(request("tail", "tools/call", name="echo")).encode() + b"\n"
    boundary = json.dumps(request(0)).encode().ljust(limit) + b"\n"
    replies = exchange(
        b"not-json\n", b'"\xff"\n', b"NaN\n", b'"\\ud800"\n', b"[" * 5000 + b"\n",
        b" " * (limit + 1) * 2 + tail, boundary, tail[:-1],
    )
    assert len(replies) == 8
    assert replies[6]["id"] == 0
    assert replies[6]["result"]["tools"] == list(TOOLS.values())
    for reply in replies[:6] + replies[7:]:
        assert reply["id"] is None
        assert reply["error"]["code"] == -32700


def test_only_caller_facing_errors_are_returned(capsys):
    def fail(name, arguments):
        if arguments:
            raise ValueError("Check the message")
        raise RuntimeError("private details")

    public, internal, after = exchange(
        request(0, "tools/call", name="echo", arguments={"message": "bad"}),
        request(1, "tools/call", name="echo"), request(2), call=fail,
    )
    result = public["result"]
    assert result["isError"] is True
    assert json.loads(result["content"][0]["text"]) == {"error": "Check the message"}
    assert internal["error"]["code"] == -32603
    assert "private details" not in str(internal)
    assert capsys.readouterr().err == ""
    assert after["result"]["tools"]


def test_notifications_have_no_response_or_effect_on_future_ids():
    notification = request(0, "tools/call", name="echo")
    del notification["id"]
    reply, = exchange(notification, cancel(0), cancel([]), request(0))
    assert reply["id"] == 0
    assert reply["result"]["tools"]
    assert exchange() == []


@pytest.mark.parametrize("extra", [0, 17])
def test_cancellation_skips_queued_call_and_suppresses_in_flight_reply(extra):
    started, finish_call, writable = Event(), Event(), Event()
    calls = []

    class Pipeline(BytesIO):
        def readline(self, size):
            if self.tell():
                started.wait(5)
            line = super().readline(size)
            if not line:
                writable.set()
                finish_call.set()
            return line

    class SlowClient(BytesIO):
        def write(self, data):
            # A full stdout pipe must not keep the reader from seeing cancel.
            finish_call.set()
            assert writable.wait(5)
            return super().write(data)

    def call(name, arguments):
        calls.append(arguments)
        started.set()
        if arguments:
            writable.set()
        assert finish_call.wait(5)
        return {}

    replies = exchange(
        request(0, "tools/call", name="echo"), cancel(0),
        request("queued", "tools/call", name="echo", arguments={"message": "skip"}),
        request(1), *(request(i + 2) for i in range(extra)),
        cancel("queued"), cancel(True), call=call, stream=Pipeline, output=SlowClient,
    )
    assert calls == [{}]
    assert sorted(reply["id"] for reply in replies) == list(range(1, extra + 2))
    assert next(reply for reply in replies if reply["id"] == 1)["result"]["tools"]
    if extra:
        assert any(reply["error"]["code"] == -32099 for reply in replies if "error" in reply)


def test_sustained_overload_aborts_before_dispatching_queued_writes(monkeypatch):
    reader_done = Event()

    class PausedQueue(Queue):
        def put(self, item, *args, **kwargs):
            if item is None:
                reader_done.set()
            return super().put(item, *args, **kwargs)

        def get(self):
            assert reader_done.wait(5)
            return super().get()

    monkeypatch.setattr("agent_memory_tools.mcp_server.Queue", PausedQueue)
    calls = [request(i, "tools/call", name="echo") for i in range(40)]
    with pytest.raises(ConnectionError, match="overload"):
        exchange(*calls)


@pytest.fixture
def stdio_server(tmp_path):
    database = tmp_path / "memory.db"
    initialize(database)
    with subprocess.Popen(
        [sys.executable, "-B", "-m", "agent_memory_tools.cli", "--db", str(database),
         "serve", "--project", "app", "--workspace", str(tmp_path)],
        cwd=tmp_path, env={"PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")},
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, pipesize=4096,
    ) as server:
        yield server


def test_client_closing_output_with_stdin_open_exits_cleanly(stdio_server):
    stdio_server.stdout.close()
    stdio_server.stdin.write(json.dumps(request(0)).encode() + b"\n")
    stdio_server.stdin.flush()
    # Keep the request pipe open while the server notices the broken reply pipe.
    status = stdio_server.wait(timeout=10)
    assert (status, stdio_server.stderr.read()) == (0, b"")


def test_overload_disconnects_even_with_a_full_output_pipe(stdio_server):
    # The echoed ID alone exceeds the pipe capacity. Wait for output without
    # draining it, then fill the queue while the first reply is in progress.
    stdio_server.stdin.write(json.dumps(request("x" * 16000)).encode() + b"\n")
    stdio_server.stdin.flush()
    assert select.select([stdio_server.stdout], [], [], 5)[0]
    stdio_server.stdin.write(b"{}\n" * 40)
    stdio_server.stdin.flush()
    assert stdio_server.wait(timeout=5) == 1
    assert b"overload" in stdio_server.stderr.read()


def test_replies_larger_than_the_pipe_are_complete(stdio_server):
    large_id = "y" * 16000
    data = b"".join(json.dumps(request(i)).encode() + b"\n" for i in [large_id, 1])
    out, err = stdio_server.communicate(data, timeout=10)
    assert stdio_server.returncode == 0 and not err
    assert [json.loads(line)["id"] for line in out.splitlines()] == [large_id, 1]


def test_official_sdk_stdio_subprocess():
    program = (
        "from agent_memory_tools.mcp_server import serve\n"
        f"serve({TOOLS!r}, lambda name, arguments: {{name: arguments['message']}})"
    )
    server = sdk.StdioServerParameters(
        command=sys.executable,
        args=["-B", "-c", program],
        env={"PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")},
    )

    async def exercise():
        async with sdk.Client(server, read_timeout_seconds=10) as client:
            assert client.protocol_version == VERSION
            listing = await client.list_tools()
            assert [tool.name for tool in listing.tools] == ["echo"]
            answer = await client.call_tool("echo", {"message": "hello"})
            assert not answer.is_error
            assert answer.structured_content is None
            block, = answer.content
            assert block.type == "text"
            assert json.loads(block.text) == {"echo": "hello"}

    asyncio.run(exercise())
