"""Store creation, consistent snapshots and full integrity checks."""

from __future__ import annotations

import os
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path
from uuid import uuid4

from .records import COLUMNS, Memory
from .search import identifiers, index_fields
from .store import previous_versions, transaction

_SIDECARS = ("-journal", "-wal", "-shm")
_TABLE_COLUMNS = {
    "memories": ("memory_key", *COLUMNS),
    "memory_history": ("project", "id", "revision", "snapshot"),
    "memory_fts": ("id", "title", "summary", "tags", "files", "hints", "body"),
    "memory_identifiers": ("memory_key", "term"),
}


def _check_destination(path: Path) -> None:
    if path.name.endswith(_SIDECARS):
        raise ValueError("destination cannot be a SQLite sidecar")
    for suffix in ("", *_SIDECARS):
        candidate = path.with_name(path.name + suffix)
        if candidate.exists() or candidate.is_symlink():
            raise FileExistsError(f"database or SQLite sidecar already exists: {candidate}")


@contextmanager
def _new_file(destination: Path):
    """Publish a complete file on the same filesystem without replacing a name."""
    _check_destination(destination)
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        candidate = Path(temp) / "memory.db"
        candidate.touch(mode=0o600)
        yield candidate
        with candidate.open("rb") as source:
            os.fsync(source.fileno())
        _check_destination(destination)
        os.link(candidate, destination)
    parent = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(parent)
    finally:
        os.close(parent)


def _schema(db: sqlite3.Connection) -> None:
    if sqlite3.sqlite_version_info < (3, 35):
        raise ValueError("SQLite 3.35+ with FTS5 is required")
    try:
        db.executescript(files("agent_memory_tools").joinpath("schema.sql").read_text(encoding="utf-8"))
    except sqlite3.OperationalError as exc:
        if "fts5" in str(exc).lower():
            raise ValueError("this Python installation needs SQLite with FTS5") from exc
        raise


def initialize(path: Path) -> None:
    with _new_file(path) as candidate:
        with closing(sqlite3.connect(candidate)) as db:
            _schema(db)
        verify(candidate)


def backup(path: Path, output: Path | None = None) -> Path:
    if output is None:
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")
        output = path.parent / "backups" / f"memory-{stamp}-{uuid4().hex[:8]}.db"
    with transaction(path) as source, _new_file(output) as candidate:
        with closing(sqlite3.connect(candidate)) as target:
            source.backup(target)
        verify(candidate)
    return output


def check_links(links: dict[tuple[str, str], str]) -> None:
    complete = set()
    for start in links:
        key = start
        seen = set()
        while key in links and key not in complete:
            if key in seen:
                raise ValueError("cyclic supersession")
            seen.add(key)
            key = (key[0], links[key])
        complete.update(seen)


def verify(path: Path) -> dict:
    """Check all records (including retired data) in one read snapshot."""
    with transaction(path) as db:
        # Per-record checks alone miss damaged tables in an empty store.
        for table, expected_columns in _TABLE_COLUMNS.items():
            columns = db.execute(f"PRAGMA table_info({table})")
            if tuple(column["name"] for column in columns) != expected_columns:
                raise ValueError(f"unexpected {table} schema")
        if [row["name"] for row in db.execute("PRAGMA index_info(identifiers_by_term)")] != ["term"]:
            raise ValueError("unexpected identifier index schema")
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("database integrity check failed")
        # SQLite 3.44 added FTS5 to PRAGMA integrity_check. On older engines,
        # run its write-shaped integrity command against a disposable copy.
        if sqlite3.sqlite_version_info < (3, 44):
            with closing(sqlite3.connect(":memory:")) as copy:
                copy.execute("PRAGMA trusted_schema=OFF")
                db.backup(copy)
                try:
                    copy.execute("INSERT INTO memory_fts(memory_fts) VALUES ('integrity-check')")
                except sqlite3.DatabaseError as exc:
                    raise ValueError("FTS5 integrity check failed") from exc
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("broken replacement or history reference")
        count = active = versions = 0
        links = {}
        for row in db.execute("SELECT * FROM memories"):
            rowid = row["memory_key"]
            entry = Memory.from_row(row)
            count += 1
            versions += len(previous_versions(db, entry))
            if entry.superseded_by:
                links[(entry.project, entry.id)] = entry.superseded_by
            if entry.status == "active":
                active += 1
                indexed = db.execute("SELECT * FROM memory_fts WHERE rowid=?", (rowid,)).fetchone()
                if indexed is None or tuple(indexed) != index_fields(entry):
                    raise ValueError("missing or inconsistent search index record")
            terms = db.execute("SELECT term FROM memory_identifiers WHERE memory_key=?", (rowid,))
            expected = identifiers(entry) if entry.status == "active" else set()
            if {term[0] for term in terms} != expected:
                raise ValueError("inconsistent identifier index")
        if active != db.execute("SELECT count(*) FROM memory_fts").fetchone()[0]:
            raise ValueError("unexpected search index record")
        check_links(links)
        return {"ok": True, "memories": count, "active": active, "previous_revisions": versions}
