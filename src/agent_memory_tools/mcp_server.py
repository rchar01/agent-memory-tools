"""Stateless MCP 2026-07-28 over newline-delimited UTF-8 JSON."""

from __future__ import annotations

import os
import select
import sys
from collections.abc import Callable, Iterator
from contextlib import redirect_stdout
from queue import Queue
from threading import Event, Lock, Thread
from typing import BinaryIO

import mcp_types as mcp
from mcp_types import methods

from . import __version__
from .records import compact, parse_json

_VERSION = "2026-07-28"
_MAX_BYTES = 64 * 1024
_QUEUE_LIMIT = 16
_SERVER_BUSY = -32099
_OVERLOAD = "MCP input overload; closing connection"
_SERVER_INFO = {"name": "agent-memory", "version": __version__}
_CACHE = {"cacheScope": "private", "ttlMs": 0}
_Incoming = mcp.JSONRPCRequest | mcp.CancelledNotification | mcp.JSONRPCError


def _error(request_id: mcp.RequestId | None, code: int, message: str, **details) -> mcp.JSONRPCError:
    error = mcp.ErrorData(code=code, message=message, **details)
    return mcp.JSONRPCError(jsonrpc="2.0", id=request_id, error=error)


def _messages(stream: BinaryIO) -> Iterator[_Incoming]:
    while line := stream.readline(_MAX_BYTES + 1):
        if not line.endswith(b"\n"):
            # Never interpret a tail of an oversized line as a new request.
            yield _error(None, mcp.PARSE_ERROR, "Oversized or incomplete message")
            while line and not line.endswith(b"\n"):
                line = stream.readline(_MAX_BYTES + 1)
            continue
        try:
            body = parse_json(line.decode("utf-8"))
        except (ValueError, RecursionError):
            yield _error(None, mcp.PARSE_ERROR, "Invalid JSON")
            continue

        if not isinstance(body, dict):
            yield _error(None, mcp.INVALID_REQUEST, "Invalid request")
            continue
        method = body.get("method")
        if "id" not in body and body.get("jsonrpc") == "2.0" and isinstance(method, str):
            # Notifications never dispatch a tool or receive a response.
            if method == "notifications/cancelled":
                try:
                    yield methods.parse_client_notification(method, _VERSION, body.get("params"))
                except ValueError:
                    pass
            continue
        try:
            yield mcp.JSONRPCRequest.model_validate(body, strict=True, extra="forbid")
        except ValueError:
            request_id = body.get("id")
            if type(request_id) not in (str, int):
                request_id = None
            yield _error(request_id, mcp.INVALID_REQUEST, "Invalid request")


def _dispatch(
    request: mcp.JSONRPCRequest, tools: dict[str, dict], call: Callable[[str, dict], dict]
) -> mcp.JSONRPCResponse | mcp.JSONRPCError:
    request_id, method, params = request.id, request.method, request.params or {}
    meta = params.get("_meta")
    if method == "initialize":
        version = params.get("protocolVersion")
    elif isinstance(meta, dict) and mcp.CLIENT_CAPABILITIES_META_KEY in meta:
        version = meta.get(mcp.PROTOCOL_VERSION_META_KEY)
    else:
        version = None
    if not isinstance(version, str):
        return _error(request_id, mcp.INVALID_PARAMS, "Missing or invalid MCP request metadata")
    if version != _VERSION or method == "initialize":
        return _error(
            request_id, mcp.UNSUPPORTED_PROTOCOL_VERSION, "Unsupported protocol version",
            data={"requested": version, "supported": [_VERSION]},
        )
    if method not in ("server/discover", "tools/list", "tools/call"):
        return _error(request_id, mcp.METHOD_NOT_FOUND, "Method not found")
    try:
        methods.validate_client_request(method, _VERSION, params)
    except ValueError:
        return _error(request_id, mcp.INVALID_PARAMS, "Invalid request parameters")

    if method == "server/discover":
        result = {**_CACHE, "supportedVersions": [_VERSION], "capabilities": {"tools": {}}}
    elif method == "tools/list":
        if "cursor" in params:
            return _error(request_id, mcp.INVALID_PARAMS, "Invalid cursor")
        result = {**_CACHE, "tools": list(tools.values())}
    else:
        name, arguments = params["name"], params.get("arguments", {})
        if name not in tools:
            return _error(request_id, mcp.INVALID_PARAMS, "Unknown tool")
        if not isinstance(arguments, dict):
            return _error(request_id, mcp.INVALID_PARAMS, "Invalid tool arguments")
        try:
            with redirect_stdout(None):
                value = call(name, arguments)
            failed = False
        except ValueError as exc:
            value, failed = {"error": str(exc)}, True
        result = {"content": [{"type": "text", "text": compact(value)}], "isError": failed}

    result["resultType"] = "complete"
    result["_meta"] = {mcp.SERVER_INFO_META_KEY: _SERVER_INFO}
    result = methods.serialize_server_result(method, _VERSION, result)
    return mcp.JSONRPCResponse(jsonrpc="2.0", id=request_id, result=result)


def _send(line: bytes, overloaded: Event) -> None:
    # A pipelined client may fill both pipes before reading any replies.
    # After select, only a PIPE_BUF-sized write is guaranteed not to block.
    fd = sys.stdout.fileno()
    remaining = memoryview(line)
    while remaining:
        if overloaded.is_set():
            raise ConnectionError(_OVERLOAD)
        if select.select([], [fd], [], 0.1)[1]:
            sent = os.write(fd, remaining[:select.PIPE_BUF])
            remaining = remaining[sent:]


def serve(tools: dict[str, dict], call: Callable[[str, dict], dict]) -> None:
    """Run calls serially on the caller's thread until stdin closes."""
    # Give the reader an independent buffer: Python must be able to finalize
    # sys.stdin even if the client closes only its reply pipe.
    def incoming() -> Iterator[_Incoming]:
        with open(sys.stdin.fileno(), "rb", closefd=False) as stream:
            yield from _messages(stream)

    try:
        _run(incoming(), _send, tools, call)
    except BrokenPipeError:
        return


def _run(
    messages: Iterator[_Incoming], send: Callable[[bytes, Event], None],
    tools: dict[str, dict], call: Callable[[str, dict], dict],
) -> None:
    # The only producer reserves one slot for EOF and a second block of
    # slots for busy replies, so cancellations can arrive during a burst.
    inbox: Queue[mcp.JSONRPCRequest | mcp.JSONRPCError | None] = Queue(maxsize=2 * _QUEUE_LIMIT + 1)
    pending: dict[mcp.RequestId, mcp.JSONRPCRequest] = {}
    lock = Lock()
    overloaded = Event()

    def read() -> None:
        try:
            for message in messages:
                with lock:
                    if isinstance(message, mcp.CancelledNotification):
                        pending.pop(message.params.request_id, None)
                        continue
                    queued = inbox.qsize()
                    if queued >= 2 * _QUEUE_LIMIT:
                        pending.clear()
                        overloaded.set()
                        return
                    if isinstance(message, mcp.JSONRPCRequest):
                        if message.id in pending:
                            message = _error(message.id, mcp.INVALID_REQUEST, "Duplicate request ID")
                        elif queued >= _QUEUE_LIMIT:
                            message = _error(message.id, _SERVER_BUSY, "Server busy; retry later")
                        else:
                            pending[message.id] = message
                    inbox.put_nowait(message)
        except OSError:
            pass
        finally:
            inbox.put_nowait(None)

    # Keep reading cancellations while a synchronous operation finishes. Never
    # interrupt a transaction; skip queued calls and discard cancelled replies.
    Thread(target=read, daemon=True).start()
    while (message := inbox.get()) is not None:
        if overloaded.is_set():
            raise ConnectionError(_OVERLOAD)
        if isinstance(message, mcp.JSONRPCRequest):
            with lock:
                if pending.get(message.id) is not message:
                    continue
            try:
                reply = _dispatch(message, tools, call)
            except Exception:  # noqa: BLE001 - never expose internal details at the RPC boundary
                reply = _error(message.id, mcp.INTERNAL_ERROR, "Internal server error")
            with lock:
                if pending.get(message.id) is not message:
                    continue
                del pending[message.id]
        else:
            reply = message
        send(reply.model_dump_json(exclude_unset=True).encode("utf-8") + b"\n", overloaded)
