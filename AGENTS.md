# Agent Instructions

## Working Safely

- Use disposable databases with an absolute `--db` path. Never test with
  personal memory stores, backups or live agent configuration.
- Keep examples and fixtures synthetic. Keep local settings, private notes
  and build output out of source control and packages.

## Implementation Constraints

- Code lives in `src/agent_memory_tools/`. Keep the Python 3.11+ CLI usable
  with the standard library. Load `mcp-types` only on the `serve` path and
  reserve server stdout for MCP messages.
- Use `MemoryStore` for record changes. Validate on write and retrieval.
  Keep revision checks, history and both search indexes in one transaction.
  Keep `records.py`, `schema.sql` and integrity checks consistent.
- Apply project scope before ranking and limiting results. Preserve the
  read-only server default and explicit opt-in for related projects.
- Keep [OpenCode permissions](docs/opencode.md#permissions) and the examples
  in `integrations/opencode/` aligned. Only `memory-manager` gets direct
  memory tools; writes require approval in the example.

## Verification

Update the literal file list in `MANIFEST.in` when adding or moving public
files. It controls the read-only container mounts and the source archive.
Keep the required test modules in `scripts/test` in sync. Restart an open
development shell after adding or replacing files.

Run `make test` and `make lint` using the [development setup](README.md#development).
Check for skipped tests. For a focused check from the host, run
`./scripts/in-container ./scripts/test tests/test_store.py`.

Run `make build`, inspect [both archives](docs/operations.md#build-distribution-archives)
and test the installed wheel with and without the MCP extra. The wheel
must include `schema.sql`.

Update the relevant [documentation](docs/README.md) and tests when changing
commands, storage, safety checks, permissions or installation.
