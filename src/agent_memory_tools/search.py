"""Local, project-scoped recall. Only selected records enter the brief."""

from __future__ import annotations

import re
import sqlite3

from .records import Memory, check_id, check_text, compact

# Preserve punctuation in flags, filenames, qualified names and language names.
_TERM = re.compile(r"(?:--|\.?/)?\.?\w+(?:(?:/\.?|[.-]|::)\w+)*(?:\+\+|#)?")


def index_fields(entry: Memory) -> tuple[str, ...]:
    return (
        entry.id,
        entry.title,
        entry.summary,
        " ".join(entry.tags),
        "\n".join(entry.files),
        "\n".join(entry.retrieve_when),
        "\n".join([entry.type, *entry.decisions, *entry.impact, entry.notes]),
    )


def identifiers(entry: Memory) -> set[str]:
    terms = {entry.id, *entry.files}
    for text in index_fields(entry):
        for token in _TERM.findall(text):
            if not token.isalnum():
                terms.add(token)
                if "/" in token:
                    terms.add(token.rsplit("/", 1)[1])
    return terms


def index_memory(db: sqlite3.Connection, key: int, entry: Memory) -> None:
    if entry.status != "active":
        return
    db.execute(
        "INSERT INTO memory_fts(rowid,id,title,summary,tags,files,hints,body)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (key, *index_fields(entry)),
    )
    db.executemany(
        "INSERT INTO memory_identifiers(memory_key,term) VALUES (?,?)",
        ((key, term) for term in identifiers(entry)),
    )


def _parameters(values: tuple[str, ...], params: dict) -> str:
    """Generate placeholders only. All terms and project names are bound values."""
    names = []
    for value in values:
        name = f"p{len(params)}"
        params[name] = value
        names.append(":" + name)
    return ",".join(names)


def _lexical(db, scope, quality, params):
    # BM25 uses table-wide statistics, even with a WHERE clause. Keep the
    # persistent index for candidate lookup and for ranking a single corpus.
    # When some active records are hidden, compute statistics only over the
    # authorized rows in this connection's in-memory temporary database.
    table = "memory_fts"
    # Two ranges let SQLite check for other projects via the (project,id) index.
    hidden = db.execute(
        f"""SELECT 1 FROM memories m WHERE (m.project<:project OR m.project>:project)
            AND m.status='active' AND NOT ({scope}) LIMIT 1""", params,
    ).fetchone()
    if hidden:
        # Older planners may choose one MATCH probe per memory for this LIMIT.
        candidates = db.execute(
            f"""SELECT m.memory_key FROM memory_fts CROSS JOIN memories m ON m.memory_key=memory_fts.rowid
                WHERE {scope} AND memory_fts MATCH :expression LIMIT 2""", params,
        ).fetchall()
        if len(candidates) < 2:
            return candidates
        db.execute("""CREATE VIRTUAL TABLE temp.scoped_fts USING fts5(
            id, title, summary, tags, files, hints, body, content='')""")
        # Scan the compact FTS content in rowid order. Probing it in project/ID
        # order creates many small FTS segments during the temporary insert.
        db.execute(
            f"""INSERT INTO scoped_fts(rowid,id,title,summary,tags,files,hints,body)
                SELECT f.rowid,f.* FROM memory_fts f CROSS JOIN memories m ON m.memory_key=f.rowid
                WHERE {scope}""", params,
        )
        table = "scoped_fts"
    return db.execute(
        f"""SELECT m.memory_key FROM {table}
            CROSS JOIN memories m ON m.memory_key={table}.rowid
            WHERE {scope} AND {table} MATCH :expression
            ORDER BY bm25({table},5,3,4,4,2,2,1) * {quality}, m.project, m.id
            LIMIT :limit""", params,
    )


def _candidates(db, project, related, query, ident, limit) -> dict[int, str]:
    params = {"project": project, "limit": limit}
    scope = "m.project=:project"
    if related:
        # Project names exclude quotes and escapes. Match a whole JSON string.
        params["link"] = compact(project)
        allowed = _parameters(related, params)
        scope += f" OR (m.project IN ({allowed}) AND instr(m.related_projects, :link)>0)"
    scope = f"m.status='active' AND ({scope})"
    if ident is not None:
        check_id(ident)
        params["id"] = ident
        rows = db.execute(
            f"SELECT m.memory_key FROM memories m WHERE {scope} AND m.id=:id "
            "ORDER BY m.project=:project DESC, m.project LIMIT :limit", params,
        )
        return {row[0]: "id" for row in rows}

    check_text("query", query, 512)
    tokens = tuple(dict.fromkeys(_TERM.findall(query)))
    if len(tokens) > 32:
        raise ValueError("use at most 32 distinct search terms")
    if not tokens:
        return {}
    terms = _parameters((*tokens, query.strip()), params)
    # ISO dates and UTC timestamps sort by calendar date.
    quality = """(1 + 0.25 * (m.project=:project) + 0.15 * m.importance
                  + 0.05 * (m.updated_at >= date('now','-30 days')))"""
    # CROSS JOIN pins the indexed term lookup on the outer side. Otherwise
    # SQLite can probe every memory in a project for even a unique filename.
    exact = db.execute(
        f"""SELECT m.memory_key FROM memory_identifiers i
            CROSS JOIN memories m USING(memory_key)
            WHERE {scope} AND i.term IN ({terms})
            GROUP BY m.memory_key
            ORDER BY count(*) DESC, {quality} DESC, m.project, m.id LIMIT :limit""",
        params,
    )
    hits = {row[0]: "exact" for row in exact}
    # Never pass user-written operators, quotes or column filters to MATCH.
    words = [token for token in tokens if token.isalnum()]
    if words and len(hits) < limit:
        params["expression"] = " OR ".join(f'"{word}"' for word in words)
        for row in _lexical(db, scope, quality, params):
            hits.setdefault(row[0], "full-text")
            if len(hits) == limit:
                break
    return hits


def _brief(entry: Memory, match: str | None, budget: int) -> dict | None:
    hit = {"id": entry.id, "project": entry.project, "revision": entry.revision, "summary": ""}
    if match:
        hit["match"] = match
    available = budget - len(compact(hit))
    if available < 12:
        return None
    # Quotes, backslashes and newlines count twice in compact JSON.
    summary = entry.summary
    if len(compact(summary)) - 2 > available:
        end = available - 1
        while len(compact(summary[:end])) - 2 >= available:
            end = end * 3 // 4
        summary = summary[:end] + "…"
    hit["summary"] = summary
    for name in ("type", "source_commit", "verified_at", "files", "decisions", "impact", "tags"):
        # Updates replace entire arrays. Never present a prefix as the full list.
        value = getattr(entry, name)
        if value and len(compact({**hit, name: value})) <= budget:
            hit[name] = value
    return hit


def search(
    db: sqlite3.Connection, project: str, related: tuple[str, ...], *,
    query: str | None, ident: str | None, limit: int, max_chars: int, explain: bool,
) -> dict:
    if (query is None) == (ident is None):
        raise ValueError("provide either a query or an id")
    if type(limit) is not int or not 1 <= limit <= 5:
        raise ValueError("limit must be an integer from 1 to 5")
    hits = _candidates(db, project, related, query, ident, limit)
    result = {"memories": []}
    remaining = max_chars - len(compact(result))
    for i, (key, match) in enumerate(hits.items()):
        row = db.execute("SELECT * FROM memories WHERE memory_key=?", (key,)).fetchone()
        entry = Memory.from_row(row)
        # Give long summaries a fair share and leave room for a usable first hit.
        budget = min(remaining, max(320, remaining // (len(hits) - i)))
        hit = _brief(entry, match if explain else None, budget)
        if hit is None:
            break
        result["memories"].append(hit)
        remaining -= len(compact(hit)) + 1
    return result
