# Operating the Store

Keep the database and backups in a private directory on a local Linux
filesystem with working SQLite locks, hard links and directory `fsync`.
New databases and snapshots have mode `0600`. They contain plaintext for
all projects, including archived records and previous revisions.

## Try v2 Alongside v1

Use v1 to back up your Markdown directory and check that the archive
contains your entries. Keep the v1 CLI for those files. If you installed
v1 in editable mode, leave its checkout on v1 and unpack v2 separately.
The alpha has no Markdown importer.

A plain `pipx install` can leave v1 in place. `make update` requires an
existing v2 database. From the v2 source directory, use an unused pipx
suffix to install `agent-memory-alpha` alongside `agent-memory`:

```sh
pipx install --suffix=-alpha '.[mcp]'
bin_dir="$(pipx environment --value PIPX_BIN_DIR)"
alpha="${bin_dir:?}/agent-memory-alpha"
"$alpha" --version
trial_dir="$(realpath -e -- "$(mktemp -d)")"
db="${trial_dir:?}/memory.db"
"$alpha" --db "$db" init
"$alpha" --db "$db" verify
```

Expect version `2.0.0a1` and zero memories. Use `"$alpha" --db "$db"`
in place of `agent-memory --db "$demo"` in the
[quick start](../README.md#quick-start), starting with `remember`.
For [OpenCode](opencode.md#configure-a-trusted-workspace), use a test
workspace with the absolute paths to the alpha executable and database.

To end the trial, disconnect the test workspace and run
`pipx uninstall agent-memory-tools-alpha`. This leaves v1 and both stores
in place. The trial database is in a temporary directory.

## Backup and Recovery

`agent-memory verify` checks the schema, SQLite integrity, foreign keys,
replacement cycles, records, revision history and both search indexes.
SQLite versions before 3.44 use an in-memory copy for the FTS5 integrity
check. Allow enough memory for a copy of the database.

`agent-memory backup` uses SQLite's snapshot API and verifies the copy.
By default, it creates a file in `backups/` next to the selected database
and prints its path. Use `--output` to choose an unused filename.
Snapshots have no automatic expiration.

To rehearse recovery, select the [source database](usage.md#select-a-database)
and choose two unused paths. This example uses the default store directory:

```sh
base="$HOME/.local/share/agent-memory-tools"
db="$base/memory.db"
snapshot="$base/backups/before-update.db"
restored="$base/recovered.db"
agent-memory --db "$db" backup --output "$snapshot" &&
  agent-memory --db "$snapshot" verify &&
  agent-memory --db "$snapshot" backup --output "$restored" &&
  agent-memory --db "$restored" verify
```

For recovery after damage, start with an existing good snapshot and skip
the first backup command. Test a known lookup against the restored path
before switching clients to it. Keep damaged files and their SQLite
sidecars together. Never overwrite the active database during recovery.

## Update a pipx Installation

This procedure applies to an existing **unsuffixed v2 installation**.
For v1, [install the alpha separately](#try-v2-alongside-v1).
Unset `MEMORY_DIR` and `AGENT_MEMORY_DIR` in the maintenance shell.
Use a reviewed checkout with the [development tools](../README.md#development).
Select the pipx launcher so another copy on `PATH` cannot shadow it:

```sh
bin_dir="$(pipx environment --value PIPX_BIN_DIR)" &&
  make update MCP=1 CMD="${bin_dir:?}/agent-memory"
```

Repeat `MCP=1` to keep server support. Omit it for a CLI-only installation.
Use `DB=/absolute/path/to/memory.db` to select a specific database.
The host backs up the database, runs the full suite in Podman, reinstalls
with pipx and verifies the database in order. Only the test step runs in
the container. A failure stops the sequence. Recheck OpenCode discovery
and a known lookup before resuming writes.

`make uninstall` removes the pipx application. Stored data, backups and
OpenCode settings stay in place.

## Build Distribution Archives

Start from a clean checkout of the reviewed commit. Use the
[development environment](../README.md#development) from the repository root:

```sh
make build
```

The runner mounts the public files listed in [MANIFEST.in](../MANIFEST.in)
read-only and gives the build write access to `dist/`. Keep that directory
for build output. The [build script](../scripts/build) stages the files in
temporary storage and uses preinstalled tools to build the source archive,
then the wheel from that archive. Older versions can remain in `dist/`.
Inspect and share only the two filenames reported by the successful build.
