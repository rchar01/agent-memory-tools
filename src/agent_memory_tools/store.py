"""Transactions shared by local maintenance commands and the agent tools."""

from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from dataclasses import asdict, replace
from pathlib import Path

from .records import (
    COLUMNS,
    EDITABLE,
    Memory,
    check_id,
    check_project,
    check_revision,
    check_text,
    compact,
    generated_id,
    now,
    parse_json,
)
from .search import index_memory, search

_INSERT = (
    f"INSERT INTO memories ({','.join(COLUMNS)}) "
    f"VALUES ({','.join(':' + key for key in COLUMNS)})"
)
_UPDATE = (
    "UPDATE memories SET "
    + ",".join(f"{key}=:{key}" for key in COLUMNS if key not in ("project", "id"))
    + " WHERE project=:project AND id=:id"
)


@contextmanager
def transaction(path: Path, *, write: bool = False):
    """Open an existing store only. Reserve the writer before reading its revision."""
    if path.is_symlink():
        raise ValueError("refusing a database symlink")
    if not path.is_file():
        raise FileNotFoundError("memory database not found; check the path or run agent-memory init")
    uri = path.absolute().as_uri() + ("?mode=rw" if write else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA temp_store=MEMORY")
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            if (db.execute("PRAGMA application_id").fetchone()[0] != 0x414D5432
                    or db.execute("PRAGMA user_version").fetchone()[0] != 1):
                raise ValueError("unrecognized memory database or schema version")
            yield db


def insert(db: sqlite3.Connection, entry: Memory) -> None:
    """Insert a validated record and its search data inside the caller's transaction."""
    if db.execute("SELECT 1 FROM memories WHERE project=? AND id=?", (entry.project, entry.id)).fetchone():
        raise ValueError("memory id already exists in this project")
    rowid = db.execute(_INSERT, entry.row()).lastrowid
    index_memory(db, rowid, entry)


def _get(db: sqlite3.Connection, project: str, ident: str) -> Memory:
    row = db.execute("SELECT * FROM memories WHERE project=? AND id=?", (project, ident)).fetchone()
    if row is None:
        raise ValueError("memory not found in this project")
    return Memory.from_row(row)


def previous_versions(db: sqlite3.Connection, current: Memory) -> list[Memory]:
    rows = db.execute(
        "SELECT revision,snapshot FROM memory_history WHERE project=? AND id=? ORDER BY revision",
        (current.project, current.id),
    )
    versions = []
    for revision, row in enumerate(rows, start=1):
        data = parse_json(row["snapshot"])
        if not isinstance(data, dict) or set(data) != set(COLUMNS):
            raise ValueError("invalid history snapshot")
        entry = Memory(**data)
        if row["revision"] != revision or (
            entry.project, entry.id, entry.revision
        ) != (current.project, current.id, revision):
            raise ValueError("history revision mismatch")
        versions.append(entry)
    if len(versions) != current.revision - 1:
        raise ValueError("incomplete memory history")
    return versions


class MemoryStore:
    """A fixed project scope. Each call opens its own short-lived connection."""

    def __init__(
        self, path: Path, project: str, *, related_projects: tuple[str, ...] = (),
        read_only: bool = False, max_chars: int = 2000,
    ):
        check_project(project)
        for related in related_projects:
            check_project(related)
        if type(max_chars) is not int or not 512 <= max_chars <= 8192:
            raise ValueError("max_chars must be between 512 and 8192")
        self.path = Path(path).absolute()
        self.project = project
        self.related_projects = tuple(related_projects)
        self.read_only = read_only
        self.max_chars = max_chars

    def _write(self):
        if self.read_only:
            raise ValueError("memory store is read-only")
        return transaction(self.path, write=True)

    def recall(
        self, *, query: str | None = None, id: str | None = None, limit: int = 3,
        include_related: bool = False, explain: bool = False,
    ) -> dict:
        if type(include_related) is not bool or type(explain) is not bool:
            raise ValueError("include_related and explain must be booleans")
        with transaction(self.path) as db:
            return search(
                db, self.project, self.related_projects if include_related else (),
                query=query, ident=id, limit=limit, max_chars=self.max_chars, explain=explain,
            )

    def remember(self, **data) -> Memory:
        if "summary" not in data or data.keys() - EDITABLE - {"id"}:
            raise ValueError("remember requires a summary and supported fields")
        if "id" not in data:
            data["id"] = generated_id(data["summary"])
        stamp = now()
        entry = Memory(project=self.project, created_at=stamp, updated_at=stamp, **data)
        with self._write() as db:
            insert(db, entry)
        return entry

    def update(self, id: str, expected_revision: int, **changes) -> Memory:
        if not changes or (changes.keys() - EDITABLE and changes.keys() != {"superseded_by"}):
            raise ValueError("provide editable fields or a replacement id")
        if "superseded_by" in changes:
            check_id(changes["superseded_by"])
            changes["status"] = "superseded"
        else:
            changes.setdefault("verified_at", None)
        return self._change(id, expected_revision, changes)

    def archive(self, id: str, expected_revision: int, reason: str) -> Memory:
        check_text("reason", reason, 500)
        return self._change(id, expected_revision, {"status": "archived", "archive_reason": reason})

    def _change(self, ident: str, revision: int, changes: dict) -> Memory:
        check_id(ident)
        check_revision(revision)
        with self._write() as db:
            old = _get(db, self.project, ident)
            if old.revision != revision:
                raise ValueError("revision conflict; recall the current memory first")
            if old.status == "archived" or (
                old.status == "superseded" and changes.get("status") != "archived"
            ):
                raise ValueError("invalid transition for an inactive memory")
            entry = replace(old, updated_at=now(), revision=revision + 1, **changes)
            if entry.status == "superseded":
                target = _get(db, self.project, entry.superseded_by)
                if target.status != "active":
                    raise ValueError("replacement must be active")
            db.execute(
                "INSERT INTO memory_history(project,id,revision,snapshot) VALUES (?,?,?,?)",
                (self.project, ident, revision, compact(asdict(old))),
            )
            rowid = db.execute(_UPDATE + " RETURNING memory_key", entry.row()).fetchone()[0]
            db.execute("DELETE FROM memory_fts WHERE rowid=?", (rowid,))
            db.execute("DELETE FROM memory_identifiers WHERE memory_key=?", (rowid,))
            index_memory(db, rowid, entry)
        return entry

    def history(self, id: str) -> list[Memory]:
        check_id(id)
        with transaction(self.path) as db:
            current = _get(db, self.project, id)
            return [*previous_versions(db, current), current]
