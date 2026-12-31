"""Validate memory records on both write and retrieval."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, date, datetime
from uuid import uuid4

from .security import scan_text

ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
PROJECT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
TYPES = (
    "decision", "contract", "procedure", "convention",
    "gotcha", "preference", "incident", "migration",
)
TEXT_LIMITS = {"summary": 1000, "title": 300, "notes": 8192}
LIST_LIMITS = {
    "tags": 64, "files": 512, "related_projects": 96, "retrieve_when": 256,
    "decisions": 1000, "impact": 1000,
}
EDITABLE = {*TEXT_LIMITS, *LIST_LIMITS, "type", "importance", "source_commit", "verified_at"}


def now() -> str:
    return datetime.now(UTC).isoformat()


def check_id(value: str) -> None:
    if not isinstance(value, str) or len(value) > 96 or not ID.fullmatch(value):
        raise ValueError("id must be a lowercase kebab-case name of at most 96 characters")


def check_project(value: str) -> None:
    if not isinstance(value, str) or not PROJECT.fullmatch(value):
        raise ValueError("invalid project name")


def check_revision(value: int) -> None:
    if type(value) is not int or value < 1:
        raise ValueError("expected a positive integer revision")


def check_text(name: str, value: str, limit: int, *, required: bool = True) -> None:
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError(f"{name} must be text of at most {limit} characters")
    if re.search(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]", value):
        raise ValueError(f"invalid characters in {name}")


def _check_date(value: str) -> None:
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("expected ISO date or timestamp")
    try:
        if len(value) == 10 and date.fromisoformat(value).isoformat() == value:
            return
        if "T" in value and datetime.fromisoformat(value).tzinfo is not None:
            return
    except ValueError:
        pass
    raise ValueError("expected ISO date or timestamp with timezone")


def generated_id(summary: str) -> str:
    check_text("summary", summary, TEXT_LIMITS["summary"])
    slug = re.sub("[^a-z0-9]+", "-", summary.lower())[:64].strip("-")
    return slug or f"memory-{uuid4().hex[:12]}"


def compact(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def parse_json(raw: str) -> object:
    def unique_fields(pairs):
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError("duplicate JSON field")
        return data

    data = json.loads(raw, object_pairs_hook=unique_fields)
    # json.loads also accepts non-finite numbers and lone surrogates.
    compact(data).encode("utf-8")
    return data


@dataclass(frozen=True, kw_only=True)
class Memory:
    project: str
    id: str
    summary: str
    created_at: str
    updated_at: str
    type: str = "decision"
    title: str = ""
    importance: float = 0.5
    tags: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    related_projects: list[str] = field(default_factory=list)
    retrieve_when: list[str] = field(default_factory=list)
    decisions: list[str] = field(default_factory=list)
    impact: list[str] = field(default_factory=list)
    notes: str = ""
    source_commit: str | None = None
    verified_at: str | None = None
    status: str = "active"
    superseded_by: str | None = None
    archive_reason: str = ""
    revision: int = 1

    def __post_init__(self) -> None:
        check_project(self.project)
        check_id(self.id)
        check_revision(self.revision)
        if self.type not in TYPES:
            raise ValueError("unsupported memory type")
        if type(self.importance) not in (int, float) or not 0 <= self.importance <= 1:
            raise ValueError("importance must be a number between 0 and 1")
        if self.status not in ("active", "superseded", "archived"):
            raise ValueError("invalid memory status")
        if self.superseded_by is not None:
            check_id(self.superseded_by)
            if self.superseded_by == self.id or self.status == "active":
                raise ValueError("invalid supersession")
        elif self.status == "superseded":
            raise ValueError("missing replacement id")
        if self.archive_reason and self.status != "archived":
            raise ValueError("unexpected archive reason")
        # An archive transition creates a revision and must retain its reason.
        check_text("archive reason", self.archive_reason, 500,
                   required=self.status == "archived" and self.revision > 1)
        if self.source_commit is not None and (
            not isinstance(self.source_commit, str)
            or not re.fullmatch(r"[a-fA-F0-9]{7,64}", self.source_commit)
        ):
            raise ValueError("invalid source commit")
        _check_date(self.created_at)
        _check_date(self.updated_at)
        if self.verified_at is not None:
            _check_date(self.verified_at)

        text = [self.project, self.id]
        for name, limit in TEXT_LIMITS.items():
            value = getattr(self, name)
            check_text(name, value, limit, required=name == "summary")
            text.append(value)
        for name, limit in LIST_LIMITS.items():
            values = getattr(self, name)
            if not isinstance(values, list) or len(values) > 32:
                raise ValueError(f"{name} must be an array of at most 32 strings")
            for value in values:
                check_text(name, value, limit)
            text.extend(values)
        if any(not ID.fullmatch(tag) for tag in self.tags):
            raise ValueError("tags must be lowercase kebab-case values")
        for project in self.related_projects:
            check_project(project)
        content = "\n".join(text)
        if len(content) > 24000:
            raise ValueError("memory exceeds 24000 characters")
        # A full record must still be eligible for supersession and archival.
        # Scan the separately bounded lifecycle fields along with its content.
        issues = scan_text("\n".join([content, self.superseded_by or "", self.archive_reason]))
        if issues:
            raise ValueError("memory failed safety checks: " + "; ".join(issues))

    def row(self) -> dict:
        values = asdict(self)
        for key in LIST_LIMITS:
            values[key] = compact(values[key])
        return values

    @classmethod
    def from_row(cls, row) -> Memory:
        values = dict(row)
        values.pop("memory_key", None)
        if tuple(values) != COLUMNS:
            raise ValueError("unexpected memory record schema")
        for key in LIST_LIMITS:
            values[key] = parse_json(values[key])
        return cls(**values)


COLUMNS = tuple(f.name for f in fields(Memory))
