# Operational runbooks

What an on-call engineer reads when paged. Every page should follow the
same shape:

1. **Symptoms** — what the alert or user report looks like.
2. **Triage** — first three commands to run.
3. **Fix** — concrete remediation steps.
4. **Verify** — proof the fix held.
5. **Backstop** — when the playbook fails, who to escalate to and what
   state to capture for the post-mortem.

| Page | When to open it |
|---|---|
| [asr-down.md](asr-down.md) | ASR `/metrics` 5xx, WS connects refused, model load failure |
| [database-migration.md](database-migration.md) | Applying a new SQL migration in dev / staging / prod |
| [key-rotation.md](key-rotation.md) | Compromised API key, leaked Gemini key, scheduled rotation |
| [incident-response.md](incident-response.md) | The general process: severity, comms, post-mortem |

Authoring conventions:

- Lead with the commands a tired engineer can copy/paste at 02:00 IST.
- All commands assume `pwd` is the repo root unless explicitly noted.
- Where a step is unknown until a `[YOU]`/`[OPS]` decision lands
  (cloud provider, observability backend, on-call rota), say so
  explicitly rather than inventing a path.
