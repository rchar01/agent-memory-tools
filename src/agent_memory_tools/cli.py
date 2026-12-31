"""Local administration and stdio server entry point."""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from dataclasses import asdict
from functools import partial
from pathlib import Path

from . import __version__
from .maintenance import backup, initialize, verify
from .records import compact, parse_json
from .store import MemoryStore, transaction
from .tools import call_tool, descriptors


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent-memory", description="Local SQLite memory for coding agents", allow_abbrev=False
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--db", type=Path, help="SQLite file (default: AGENT_MEMORY_DB or "
                        "~/.local/share/agent-memory-tools/memory.db)")
    sub = parser.add_subparsers(
        dest="command", required=True, parser_class=partial(argparse.ArgumentParser, allow_abbrev=False)
    )
    sub.add_parser("init", help="Create a new, empty database")
    sub.add_parser("verify", help="Check all records, revision history and indexes")
    snapshot = sub.add_parser("backup", help="Create a verified SQLite snapshot")
    snapshot.add_argument("--output", type=Path, help="New file (default: sibling backups/ directory)")

    project = argparse.ArgumentParser(add_help=False)
    project.add_argument("--project", required=True, help="Fixed project name")
    lookup = argparse.ArgumentParser(add_help=False, parents=[project])
    lookup.add_argument("--allow-related", action="append", default=[], metavar="PROJECT",
                        help="Also permit linked records from this project (repeatable)")
    lookup.add_argument("--max-chars", type=int, default=2000, help="Recall budget, 512–8192")

    recall = sub.add_parser("recall", parents=[lookup], help="Find active memories")
    by = recall.add_mutually_exclusive_group(required=True)
    by.add_argument("--id")
    by.add_argument("--query")
    recall.add_argument("--limit", type=int, default=3, help="Return 1–5 results")
    recall.add_argument("--explain", action="store_true", help="Include the matching method")
    for name, help_text in (("remember", "Create a memory"), ("update", "Correct or supersede a memory")):
        write = sub.add_parser(name, parents=[project], help=help_text)
        write.add_argument("--input", required=True, help="JSON file or - for stdin")
    archive = sub.add_parser("archive", parents=[project], help="Retire a memory")
    archive.add_argument("--id", required=True)
    archive.add_argument("--expected-revision", type=int, required=True)
    archive.add_argument("--reason", required=True)
    history = sub.add_parser("history", parents=[project], help="Inspect all revisions of one ID")
    history.add_argument("--id", required=True)

    server = sub.add_parser("serve", parents=[lookup], help="Run the optional MCP server over stdio")
    server.add_argument("--workspace", type=Path, required=True, help="Expected absolute working directory")
    access = server.add_mutually_exclusive_group()
    access.add_argument("--read-only", action="store_true", help="Expose only recall (default)")
    access.add_argument("--allow-writes", action="store_true", help="Also expose remember, update and archive")
    return parser


def _database(path: Path | None) -> Path:
    if path is not None:
        return path.expanduser()
    if configured := os.environ.get("AGENT_MEMORY_DB"):
        return Path(configured).expanduser()
    if os.environ.get("AGENT_MEMORY_DIR"):
        raise ValueError("AGENT_MEMORY_DIR cannot select a database; use --db or AGENT_MEMORY_DB")
    return Path.home() / ".local/share/agent-memory-tools/memory.db"


def _input(path: str) -> dict:
    if path == "-":
        raw = sys.stdin.buffer.read(65537)
    else:
        with Path(path).expanduser().open("rb") as stream:
            raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("input exceeds 64 KiB")
    try:
        data = parse_json(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise ValueError("expected a UTF-8 JSON object") from None
    if not isinstance(data, dict) or not data:
        raise ValueError("expected a nonempty JSON object")
    return data


def _serve(store: MemoryStore, workspace: Path) -> None:
    workspace = workspace.expanduser()
    if not workspace.is_absolute() or workspace.resolve(strict=True) != Path.cwd():
        raise ValueError("working directory does not match the configured workspace")
    try:
        from .mcp_server import serve
    except ImportError as exc:
        raise ValueError("MCP support unavailable; install agent-memory-tools[mcp]") from exc
    # Fail during discovery instead of silently serving a typo or unrelated DB.
    with transaction(store.path) as db:
        db.execute("SELECT rowid FROM memory_fts LIMIT 0")
    serve(descriptors(store), partial(call_tool, store))


def _run(args: argparse.Namespace) -> dict | None:
    command = args.command
    path = _database(args.db)
    if command == "init":
        initialize(path)
        return {"database": str(path)}
    if command == "verify":
        return verify(path)
    if command == "backup":
        return {"backup": str(backup(path, args.output.expanduser() if args.output else None))}
    if command in ("serve", "recall"):
        store = MemoryStore(
            path, args.project, related_projects=tuple(args.allow_related), max_chars=args.max_chars,
            read_only=command == "recall" or not args.allow_writes,
        )
        if command == "serve":
            _serve(store, args.workspace)
            return None
        return store.recall(
            query=args.query, id=args.id, limit=args.limit,
            include_related=bool(args.allow_related), explain=args.explain,
        )
    store = MemoryStore(path, args.project, read_only=command == "history")
    if command == "history":
        return {"revisions": [asdict(item) for item in store.history(args.id)]}
    if command == "archive":
        arguments = {"id": args.id, "expected_revision": args.expected_revision, "reason": args.reason}
    else:
        arguments = _input(args.input)
    return call_tool(store, command, arguments)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = _run(args)
        if result is not None:
            print(compact(result))
        return 0
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"agent-memory: error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
