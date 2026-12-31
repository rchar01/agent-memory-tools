# News

## v2.0.0a1 - 2026-12-31

**Using v1?** Back up your Markdown directory and keep the v1 CLI for
existing memories. This alpha starts with a new SQLite database and
does not import Markdown. [Try v2 alongside v1](docs/operations.md#try-v2-alongside-v1)
instead of running `make update`.

The [quick start](README.md#quick-start) shows how to save a fact and
find it by file path. Recall searches one project by default. Each
result includes a revision so you can check what changed before editing.
If someone else edited the record first, the CLI rejects the stale edit.

With [OpenCode](docs/opencode.md), `memory-manager` can look up project
knowledge through a local MCP server. It starts with read-only access.
The example asks for approval on each write when you enable writes.

See the [changelog](CHANGELOG.md) for command changes and requirements.

[News through v1.1.0](https://codeberg.org/rch/agent-memory-tools/src/tag/v1.1.0/NEWS.md)
