<div align="center">
  <img src="assets/brand/agent-memory-tools-forge-avatar-transparent-512.png" width="160" alt="">
</div>

# Agent Memory Tools

Agent Memory Tools stores project knowledge for coding agents in a local
SQLite database. Use `agent-memory` to look up a decision, a dependency or
a recurring problem by keyword, file path or ID. Each result includes the
project, memory ID and revision so you can check the source.

With [OpenCode](docs/opencode.md), the primary agent delegates memory
requests to `memory-manager`. The subagent uses a local MCP server over
stdio. It starts with read-only access.

[Documentation](docs/README.md) · [News](NEWS.md) · [Changelog](CHANGELOG.md)

## Requirements

Linux, Python 3.11+ and SQLite 3.35+ with FTS5 in Python's `sqlite3` module.
The CLI uses only the standard library. Storage and search run locally
without a network service, Node.js or a separate model.

## Quick Start

**Already using v1?** [Try the alpha alongside v1](docs/operations.md#try-v2-alongside-v1).
The new CLI uses a separate SQLite database and does not import Markdown.

From the repository root, install with `pipx` and add its application
directory to this shell's `PATH`. The `mcp` extra includes the server
for OpenCode. For the CLI alone, use `pipx install .`.

```sh
pipx install '.[mcp]'
bin_dir="$(pipx environment --value PIPX_BIN_DIR)"
export PATH="${bin_dir:?}:$PATH"
agent-memory --version
```

Check that the version is `2.0.0a1`. Save a fact in a temporary database
and find it by file path:

```sh
demo_dir="$(realpath -e -- "$(mktemp -d)")"
demo="${demo_dir:?}/memory.db"
agent-memory --db "$demo" init
agent-memory --db "$demo" remember --project billing --input - <<'JSON'
{"id":"billing-tests","type":"gotcha","summary":"Billing integration tests require Redis.","files":["tests/conftest.py"]}
JSON
agent-memory --db "$demo" recall --project billing --query "tests/conftest.py"
agent-memory --db "$demo" verify
```

Recall should return `billing-tests` at revision 1, and `verify` should
report one active memory. To try the same lookup in OpenCode, follow
[setup and delegation checks](docs/opencode.md#configure-a-trusted-workspace)
using project `billing` and the database path printed by `init`.

## Using Project Memory

Run `agent-memory init` once to create a permanent store. See
[database selection](docs/usage.md#select-a-database) for the default path
and overrides. Search is scoped to one project by default. Updates and
archives require the current revision and retain history.

**Privacy:** Databases and backups contain plaintext, including archived
records. Keep them outside version control. OpenCode sends delegated
requests and results to its configured model. Keep secrets out of memory.

[CLI examples](docs/usage.md) · [Backup and recovery](docs/operations.md) · [Record format and search](docs/memory-system-spec.md)

## Development

Run these commands from the repository root with GNU Make, Bash and
rootless Podman. The first run downloads the Python image and development
tools. Tests, linting and packaging run offline with disposable storage.

```sh
make test
make lint
make build
```

`make shell` opens `/workspace` with the files in [MANIFEST.in](MANIFEST.in)
mounted read-only. Run task scripts directly, for example
`./scripts/test tests/test_store.py`. Edit on the host and restart the
shell after adding or replacing files.

`make build` writes the [distribution archives](docs/operations.md#build-distribution-archives)
to `dist/`. Run `make help` for installation and maintenance commands.

## License

[MIT License](LICENSE)
