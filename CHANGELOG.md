# Changelog

## [2.0.0a1] - 2026-12-31

**Breaking:** The CLI now uses SQLite. It cannot read v1 Markdown stores
or restore v1 backup archives. Back up the old store and
[install the alpha separately](docs/operations.md#try-v2-alongside-v1).

### Changed

- The CLI requires Linux, Python 3.11+ and SQLite 3.35+ with FTS5.
- Select a database with `--db` or `AGENT_MEMORY_DB` in place of
  `--memory-dir` or `AGENT_MEMORY_DIR`.
- Use `remember` and `recall` in place of `write` and `retrieve`. Both
  require `--project`. `remember` accepts JSON only. `recall` returns
  compact JSON and ranks exact identifier matches ahead of full-text hits.
- `backup` creates a verified SQLite snapshot. Snapshots include all
  projects and revisions in plaintext and never overwrite an existing file.
- `make test` now runs in rootless Podman.

### Added

- `update` and `archive` require the current revision. `history` shows
  prior and current versions. Recall returns active records only.
- With the `mcp` extra, `serve` exposes recall over stdio to clients that
  support MCP `2026-07-28` discovery. Writes and recall across linked
  projects require explicit opt-in.
- `make shell`, `make lint` and `make build` use the same development
  container as the tests.

### Removed

- `index-update` and `clean`. Changes update both search indexes
  automatically. Use `update` to supersede a record or `archive` to retire it.
- Bundled memory skills and their Make targets. Use the
  [OpenCode configuration and subagent](docs/opencode.md) for delegation.

[Changelog through v1.1.0](https://codeberg.org/rch/agent-memory-tools/src/tag/v1.1.0/CHANGELOG.md)
