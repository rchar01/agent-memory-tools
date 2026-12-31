## Project Memory

Delegate historical questions to `memory-manager` when prior decisions or
cross-project contracts could affect the task. Include the project, identifiers
and specific question. Skip memory for routine edits. Verify returned evidence
against the current project before acting.

After a verified, durable change, send the outcome, evidence and affected
paths to `memory-manager` if a memory update is warranted. Leave secrets and
transcripts out of the request. Use the subagent for memory access; leave
database administration to the operator.
