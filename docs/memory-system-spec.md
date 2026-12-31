# Memory System Specification

The authoritative store is an SQLite file on a trusted local filesystem.
The [schema](../src/agent_memory_tools/schema.sql) identifies it with
application ID `0x414d5432` and schema version 1. An unknown version fails
closed. The application opens one connection per operation and takes the
SQLite writer lock before checking an expected revision.

## Records

`(project, id)` is unique, including inactive records. Project names are
case-sensitive, start with an ASCII letter or digit and permit `.`, `_`
and `-` after it. Use distinct names even for unrelated projects with the
same directory basename.

| Field | Rules |
| --- | --- |
| `id` | Stable lowercase ASCII kebab-case, up to 96 characters. Omit on create to derive a slug from the summary, with a generated fallback. A collision fails. |
| `project` | Fixed by the operator at launch, up to 96 characters. |
| `summary` | Required and nonblank, up to 1,000 characters. Put the key fact here. |
| `type` | `decision` (default), `contract`, `procedure`, `convention`, `gotcha`, `preference`, `incident` or `migration`. |
| `importance` | Number between 0 and 1 inclusive; default 0.5. |
| `title`, `notes` | Optional strings of up to 300 and 8,192 characters respectively. |
| `tags`, `files` | Arrays of lowercase kebab-case tags (64 characters each) and file references (512 each). File references are data; the server never opens them. |
| `related_projects`, `retrieve_when` | Project names and search hints (256 characters per hint). |
| `decisions`, `impact` | Arrays of short statements (1,000 characters each). |
| `source_commit`, `verified_at` | Optional 7–64 digit hexadecimal Git reference and ISO date or timestamp with time zone. Use `null` to clear. |

Arrays contain up to 32 nonblank strings each. Project, ID and content have
a combined 24,000-character limit, including separators. Replacement IDs and
archive reasons have separate limits and undergo the same safety checks.
The store screens for common secret patterns, prompt injection, Unicode
format controls, large diffs and long logs.
These checks are heuristic. Review content before sending it to the tool.

The store assigns `created_at`, `updated_at`, `revision` (initially 1),
`status`, `superseded_by` and `archive_reason`. It records timestamps in UTC.
Source claims and verification dates come from the caller. The service
never consults Git.

## Lifecycle

| Operation | Preconditions | Result |
| --- | --- | --- |
| Remember | Unused ID | Active, revision 1 |
| Correct | Active, matching revision | Active with updated fields |
| Supersede | Active, matching revision, different active target in this project | Superseded, linked to the replacement |
| Archive | Active or superseded, matching revision, nonblank reason up to 500 characters | Archived, preserving any link |

Each change stores the previous record in `memory_history`, increments the
revision, and updates both search indexes in the same transaction. A failure
rolls back the transaction. An archived entry cannot be edited or reactivated.
An earlier replacement can itself be retired later. History stays available
locally. Archiving retains data, including copies in snapshots.

## Retrieval

1. Filter to active records owned by the current project or explicitly
   permitted, linked projects. Apply the same rules to ID lookups.
2. For text queries, use a case-sensitive identifier index for IDs, paths,
   basenames and terms such as `JWT_SECRET`, `--max-chars` and `C++`.
   SQLite's default FTS tokenizer would conflate `src/a-b.py` and `src/a_b.py`.
3. Use quoted alphanumeric terms joined with OR for full-text search.
   FTS5 BM25 weights IDs, titles, summaries, tags, files, hints and body
   differently. Body includes type, decisions, impact and notes. No raw
   query operators or SQL are accepted.
4. Prefer exact hits, merge lexical hits in rank order and deduplicate.
   Project match, importance and updates in the last 30 days can boost
   relevant records. Break ties by project and ID. If the store contains
   inaccessible active records and several lexical hits need ranking, use
   a temporary in-memory FTS5 index of the permitted entries. This keeps
   other projects' private text out of BM25 statistics. The extra pass scans
   the active index and uses memory proportional to the visible corpus.
   A database per project avoids this pass and allows separate filesystem
   permissions. Linked recall only works within a single database.
5. Revalidate each selected record, then return a compact JSON brief.
   Project, ID, revision and summary come first. Long summaries may end
   with `…`; optional evidence and lower-ranked hits may be omitted to
   stay within budget. Arrays appear in full or are omitted. An absent
   field may still contain data. The budget covers the JSON text inside the MCP
   result, excluding protocol framing.

No transcript capture, embedding model or model downloads are involved.
An unsuccessful search for a paraphrase may merit a second query using
the names of known dependencies or files.
