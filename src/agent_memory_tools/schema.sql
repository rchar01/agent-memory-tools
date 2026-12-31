-- AMT2, schema revision 1. Only a new, private database receives this schema.
PRAGMA application_id = 0x414d5432;
PRAGMA user_version = 1;

CREATE TABLE memories (
    memory_key INTEGER PRIMARY KEY,
    project TEXT NOT NULL,
    id TEXT NOT NULL,
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    type TEXT NOT NULL,
    title TEXT NOT NULL,
    importance REAL NOT NULL CHECK (importance BETWEEN 0 AND 1),
    tags TEXT NOT NULL,
    files TEXT NOT NULL,
    related_projects TEXT NOT NULL,
    retrieve_when TEXT NOT NULL,
    decisions TEXT NOT NULL,
    impact TEXT NOT NULL,
    notes TEXT NOT NULL,
    source_commit TEXT,
    verified_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('active', 'superseded', 'archived')),
    superseded_by TEXT,
    archive_reason TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    UNIQUE (project, id),
    CHECK (superseded_by IS NULL OR (id <> superseded_by AND status <> 'active')),
    CHECK (status <> 'superseded' OR superseded_by IS NOT NULL),
    FOREIGN KEY (project, superseded_by) REFERENCES memories(project, id)
        DEFERRABLE INITIALLY DEFERRED
);

CREATE TABLE memory_history (
    project TEXT NOT NULL,
    id TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    snapshot TEXT NOT NULL,
    PRIMARY KEY (project, id, revision),
    FOREIGN KEY (project, id) REFERENCES memories(project, id)
);

CREATE VIRTUAL TABLE memory_fts USING fts5(
    id, title, summary, tags, files, hints, body
);

-- FTS5 treats punctuation as separators. Keep spelling for engineering terms.
CREATE TABLE memory_identifiers (
    memory_key INTEGER NOT NULL REFERENCES memories(memory_key),
    term TEXT NOT NULL,
    PRIMARY KEY (memory_key, term)
) WITHOUT ROWID;
CREATE INDEX identifiers_by_term ON memory_identifiers(term);
