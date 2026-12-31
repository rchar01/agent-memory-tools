<div align="center">
  <img src="assets/brand/agent-memory-tools-forge-avatar-transparent-512.png" width="160" alt="">
</div>

# Agent Memory Tools

Agent Memory Tools stores project decisions and troubleshooting notes in
a local SQLite database. In a later session, your coding agent can use
`agent-memory` to find them by file path, keyword or ID.

[Documentation](docs/README.md) · [News](NEWS.md) · [Changelog](CHANGELOG.md)

## Requirements

- Linux and Python 3.11+
- SQLite 3.35+ with FTS5 available through Python's `sqlite3` module
- `pipx` for installation, plus `mktemp` and `realpath` for the example

The CLI uses only the Python standard library. Storage and search run
locally without a network service, Node.js or a model.

## Quick Start

**Using v1?** Back up your Markdown store with the
[v1.1.0 CLI](https://codeberg.org/rch/agent-memory-tools/src/tag/v1.1.0) and
[install the alpha separately](docs/operations.md#try-v2-alongside-v1).
The alpha cannot read v1 entries or restore v1 backups.

Unpack the [v2.0.0a1 source archive](https://codeberg.org/rch/agent-memory-tools/archive/v2.0.0a1.tar.gz)
in an empty directory and enter `agent-memory-tools/`. If you use Git,
start at the root of a `v2.0.0a1` checkout.

Install `agent-memory` for your account and add it to this shell's `PATH`.
The `mcp` extra includes the server for [OpenCode](#opencode). For the
CLI alone, use `pipx install .` on the first line.

```sh
pipx install '.[mcp]'
bin_dir="$(pipx environment --value PIPX_BIN_DIR)"
export PATH="${bin_dir:?}:$PATH"
agent-memory --version
```

Check that the version is `2.0.0a1`. In the same shell, save a fact in a
temporary database and find it by file path. The example runs without
Redis or the test file.

```sh
demo_dir="$(realpath -e -- "$(mktemp -d)")"
demo="${demo_dir:?}/memory.db"
agent-memory --db "$demo" init

agent-memory --db "$demo" remember \
  --project billing --input - <<'JSON'
{
  "id": "billing-tests",
  "type": "gotcha",
  "summary": "Billing integration tests require Redis.",
  "files": ["tests/conftest.py"]
}
JSON

agent-memory --db "$demo" recall \
  --project billing --query "tests/conftest.py"
agent-memory --db "$demo" verify
```

`recall` returns the Redis requirement from `billing-tests` at revision 1.
`verify` reports one active memory.

## Using Project Memory

`recall` searches active memories in one project by default. Repeat the
lookup with `--project checkout` to get `{"memories":[]}` (exit `0`).
Operational errors exit with `1` and invalid command syntax with `2`.

Each match includes the project, ID and revision. `update` and `archive`
reject stale revisions. Use `history` to see what changed.

Run `agent-memory --help` or see the [CLI examples](docs/usage.md) and
[record format and search rules](docs/memory-system-spec.md).

## Configuration

Keep databases and [backups](docs/operations.md#backup-and-recovery) in
a private directory outside the repository. They contain all projects,
previous revisions and archived records in plaintext. Never store secrets.

The default database is `~/.local/share/agent-memory-tools/memory.db`.
To [choose another file](docs/usage.md#select-a-database), set
`AGENT_MEMORY_DB` or pass `--db` before the command. `--db` takes
precedence. Run `agent-memory init` once to create the selected database.

## OpenCode

In the [example configuration](integrations/opencode/opencode.json.example),
only `memory-manager` can call the memory tools. The local MCP server
uses stdio and starts read-only. If you enable writes, the example asks
for approval before each change.

OpenCode sends delegated requests and results to the selected model.
[Configure OpenCode v2](docs/opencode.md#configure-a-trusted-workspace)
for project `billing` using the absolute path `init` printed for the
[temporary database](#quick-start). In a `build` session, try:

> Ask `memory-manager` which service the billing integration tests require.

## Development

Run these commands from the repository root with GNU Make, Bash and
rootless Podman. The first run downloads the Python image and tools.
The tasks run offline. `make build` writes the
[source archive and wheel](docs/operations.md#build-distribution-archives)
to `dist/`, replacing files with the same names.

```sh
make test
make lint
make build
```

Use `make help` to list targets. For interactive work, `make shell` opens
`/workspace` with the files in [MANIFEST.in](MANIFEST.in) mounted read-only.
Run scripts directly inside the container, for example
`./scripts/test tests/test_store.py`. Edit on the host and restart the
shell after adding or replacing files.

## License

[MIT License](LICENSE)
