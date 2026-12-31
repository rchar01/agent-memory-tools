# CLI Usage

Use `agent-memory --help` to list commands and `agent-memory COMMAND --help`
for command options. See the [quick start](../README.md#quick-start) for
installation and [OpenCode integration](opencode.md) for MCP setup.

## Select a Database

Use the global `--db` option **before** the command. Otherwise the CLI uses
`AGENT_MEMORY_DB`, then `~/.local/share/agent-memory-tools/memory.db`. Use a
private directory outside the repository. `init` creates an empty database
and refuses to overwrite an existing file. `backup` creates a verified copy.
Other commands require an existing store.

If `AGENT_MEMORY_DIR` is still set for v1, specify `--db` or
`AGENT_MEMORY_DB`. Otherwise v2 stops before opening the default store.

The examples below use a separate temporary database. Run them in order
in the same shell:

```sh
example_dir="$(realpath -e -- "$(mktemp -d)")"
db="${example_dir:?}/memory.db"
agent-memory --db "$db" init
agent-memory --db "$db" verify
```

Successful commands print one compact JSON object. `serve` reserves stdout
for MCP. Operational errors go to stderr with exit code 1. Invalid command
syntax exits with code 2.

## Create and Recall

Write UTF-8 JSON with `--input FILE` or `--input -` for stdin. The 64 KiB
input limit includes JSON formatting. Duplicate keys and unknown fields are
errors. Supply `--project` separately.

```sh
agent-memory --db "$db" remember --project billing --input - <<'JSON'
{
  "id": "billing-redis-tests",
  "type": "gotcha",
  "summary": "Billing integration tests require Redis.",
  "tags": ["redis", "testing"],
  "files": ["tests/integration/conftest.py"],
  "related_projects": ["checkout"],
  "importance": 0.8
}
JSON

agent-memory --db "$db" recall --project billing --query "Redis testing" --explain
agent-memory --db "$db" recall --project billing --id billing-redis-tests
agent-memory --db "$db" recall --project checkout --allow-related billing --query "conftest.py"
```

A successful write returns `project`, `id`, `revision` and `status`. Recall
returns a `memories` array; an empty array is a successful search. `--explain`
adds the match method. Supply either `--id` or a query of up to 512 characters
and 32 distinct terms. `--limit` is 1–5 (default 3). `--max-chars` sets the
compact JSON budget to 512–8,192 characters (default 2,000).

Cross-project recall needs an explicit `--allow-related SOURCE` for each
source project. Its entries must also list the current project under
`related_projects`. An MCP client must additionally set `include_related: true`
in the recall request. Writes always target the configured project.

## Correct, Replace or Archive

Check the current revision first. A correction replaces the supplied fields,
including entire arrays. It clears `verified_at` unless supplied again.
Superseding or archiving a record preserves its verification date.
If another writer has changed the record, review the new revision before
retrying.

```sh
agent-memory --db "$db" update --project billing --input - <<'JSON'
{"id":"billing-redis-tests","expected_revision":1,"summary":"The fixture starts Redis automatically."}
JSON

agent-memory --db "$db" remember --project billing --input - <<'JSON'
{"id":"shared-test-fixture","type":"procedure","summary":"Run integration tests with the shared service fixture."}
JSON

agent-memory --db "$db" update --project billing --input - <<'JSON'
{"id":"billing-redis-tests","expected_revision":2,"superseded_by":"shared-test-fixture"}
JSON

agent-memory --db "$db" archive --project billing --id billing-redis-tests \
  --expected-revision 3 --reason "Replaced and documented."
agent-memory --db "$db" history --project billing --id billing-redis-tests
```

Create the replacement before superseding its predecessor. These are two
independent transactions. If the second fails, both entries can remain
active. `history` is an administrative view with full prior and current
values. Keep its output private.

See the [record specification](memory-system-spec.md) for field limits and
[operations guide](operations.md) for backups and recovery.
