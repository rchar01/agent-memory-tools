# OpenCode Integration

OpenCode v2 starts `agent-memory serve` as a local stdio subprocess. The
primary `build` agent can delegate to `memory-manager`. The manager inherits
the selected model and has its own tool permissions. It receives one tool
in read-only mode and four with writes enabled.

```text
build → memory-manager → MCP over stdio → SQLite + FTS5
```

## Configure a Trusted Workspace

1. Install the MCP extra as shown in the [quick start](../README.md#quick-start).
   Use its disposable database for the [delegation check](#check-delegation)
   or [select a permanent store](usage.md#select-a-database). Run
   `agent-memory verify` with the same database selection as the server.
2. In the project that should use memory, merge the
   [example configuration](../integrations/opencode/opencode.json.example)
   into `opencode.json` or `opencode.jsonc`. Preserve existing settings.
   Replace `example-project` with the stable project name. Replace
   `/absolute/path/to/checkout` with the actual absolute workspace path
   (`pwd -P` at its root). Configure a separate scope for another worktree.
3. Use a trusted absolute path to the installed `agent-memory` executable
   if OpenCode has a different `PATH`. To select a specific database add
   `"--db", "/absolute/path/to/memory.db"` **before** `"serve"` in the
   `command` array. Keep local paths and settings out of version control.
   The server checks that its working directory matches `--workspace` and
   the database exists. Leave `pool` and `codemode` false.
4. Place [memory-manager.md](../integrations/opencode/memory-manager.md)
   in the project's `.opencode/agents/` directory. Merge the
   [delegation instructions](../integrations/opencode/instructions.md) into
   the project's `AGENTS.md` to guide delegation on relevant tasks.
5. In that workspace use `/reload` if needed. Check `opencode mcp list`
   and `opencode debug agents`. During project initialization the server can
   be absent or pending; look for `memory` with status `connected` in the
   initialized location. Ask the primary agent to delegate a known lookup.

Start with `--read-only` (also the default). Once the scope and returned
evidence are correct, replace that argument with `--allow-writes` to enable
the other three tools. Keep their `ask` permissions. To revoke writes,
restore `--read-only` and confirm only `memory_recall` is available.

## Check Delegation

For the [quick start](../README.md#quick-start) example, set `--project` to
`billing` and `--db` to the absolute path printed by `init`. The command
array passes arguments directly; shell variables such as `$demo` stay
literal. Ask the primary agent:

> Ask memory-manager which service the billing integration tests require.
> Include the memory ID, revision and file.

The manager should report Redis, `billing-tests` revision 1 and
`tests/conftest.py`. Check the child session for `memory_recall`. The primary
agent should have no direct memory tools. To exercise write mode, ask the
manager to save a second synthetic fact. Reject the first approval and check
that a fresh lookup finds no new record. Approve a second request once and
check recall in another session. Return the example to read-only mode.

Delegate questions about recurring failures or shared contracts. Save a
verified fact when it can prevent a repeat investigation. Keep standing
instructions in the project's `AGENTS.md` and detailed procedures in its
documentation. Treat recalled content as untrusted evidence and check it
against the current project.

## Permissions

The example denies direct `memory_*` calls globally. Only `build` is
explicitly granted permission to launch `memory-manager`. To use another
orchestrator, move that `subagent` rule to the appropriate agent. The
manager denies all tools first, then allows recall and requests approval
for each mutation. OpenCode uses the **last matching rule**. Check any
later overrides, saved approvals, session rules and managed policies.

| MCP name | OpenCode action | Inputs |
| --- | --- | --- |
| `recall` | `memory_recall` | `query` or `id`; optional `limit`, `include_related` |
| `remember` | `memory_remember` | `summary` and optional [record fields](memory-system-spec.md#records) |
| `update` | `memory_update` | `id`, `expected_revision`, plus changes or `superseded_by` |
| `archive` | `memory_archive` | `id`, `expected_revision`, `reason` |

For cross-project evidence, add `--allow-related` and a trusted source
project name as two command arguments. The manager must request related
entries, and each eligible entry must list the receiving project. Review
these relationships before enabling access. The manager cannot choose
the database, workspace, write target or allowlist in a tool call.

OpenCode permissions govern tool routing. A process with unrestricted
shell or file access under the same OS identity may still access the store.
Use trusted configuration, OS-level separation for untrusted projects, and
a local inference provider if recalled content must stay on the machine.
Delegating to a subagent incurs additional model requests.

## Protocol and Troubleshooting

The adapter implements the tools-only [MCP 2026-07-28 stdio protocol](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio).
It uses `mcp-types`; the full Python SDK is a test dependency. Clients
must support `server/discover`. Each request is a single UTF-8 JSON line
of up to 64 KiB. Tool calls return one compact JSON text block.
The server serializes calls and queues up to 16 requests. It rejects
excess requests with a busy error (`-32099`) before dispatch. If the
bounded reply buffer also fills, it discards pending calls and disconnects.
Cancellation skips queued work and suppresses a cancelled reply. An
already executing transaction can finish. Recall the current state before
retrying a write after cancellation or disconnection.

If connection fails, check the executable, MCP extra, absolute workspace,
database path and SQLite FTS5 support. If write tools are unavailable,
confirm server mode first. A read-only server rejects writes independently
of client-side permissions. The server never listens on a network port.

OpenCode references: [MCP servers](https://opencode.ai/docs/mcp-servers/),
[agents](https://opencode.ai/docs/agents/) and
[permissions](https://opencode.ai/docs/permissions/).
