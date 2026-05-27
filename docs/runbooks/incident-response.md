# Runbook: incident response

The general framework, called by every other runbook in this folder
when their specific fix doesn't hold. Adapt severity definitions to
match the SLO you publish to customers (`[YOU]` once SLOs are set —
runbook §Phase 3).

## Severity definitions

| Sev | Definition | Response time | Examples |
|---|---|---|---|
| **SEV-1** | Production service unavailable, OR a security incident with active exploitation, OR customer-data exposure | < 15 min | ASR + TTS both down; leaked key being actively misused; database compromise |
| **SEV-2** | Major degradation: one service down OR feature broken for >25 % of users OR significant performance regression | < 1 hour | ASR down (TTS up); p95 turn latency > 5 s sustained; auth gate misconfigured |
| **SEV-3** | Minor degradation, single-customer impact, or successfully handled internal-only failures | next business day | One tenant exceeding rate limits; one Grafana panel blank; flaky test in CI |
| **SEV-4** | Observed anomaly, no user impact yet | weekly review | Slow upward drift in p95 latency; one host's disk hitting 70 % |

When in doubt, classify higher. Demoting later is easy; the inverse is
how customer trust gets burned.

## Lifecycle

```
[ detect ] → [ triage ] → [ stabilise ] → [ resolve ] → [ post-mortem ]
```

### 1. Detect

Source can be:
- Alert from Grafana / Prometheus (when alert rules land —
  `[OPS]` §HARDEN-1.3 includes the four must-have rules).
- Customer report.
- Log noise picked up by humans browsing.
- A failed deploy / CI red.

Anyone who notices declares the incident — don't wait for permission.

### 2. Triage (first 15 minutes of a SEV-1/2)

Open a war room (a chat channel, even if it's a thread in the project
chat for now). Assign three roles, even if it's three hats on one
person:

| Role | Owns |
|---|---|
| **Incident Commander (IC)** | Decisions, comms cadence, declaring resolved |
| **Investigator** | Driving the technical fix; reads logs / dashboards |
| **Scribe** | Timeline of every command run, every decision, every observation; this becomes the post-mortem skeleton |

First three commands the Investigator runs are always service-specific
— see the per-service runbook (`asr-down.md` etc.). The IC's first
question is always "do we have customer impact, and if yes, how do we
tell them?"

### 3. Stabilise

Goal: stop the bleeding, even if the fix is ugly. Examples:

- Roll back a deploy by re-pulling the previous `sha-<short>` image
  tag.
- Disable a feature flag (none exist today; if they're added later,
  document the env var here).
- Scale a service to 0 replicas if it's making things worse.
- Failover to a known-good DB backup (Phase 2 once PITR is configured).

If the fix is a code change rather than a rollback, gate it behind a
smaller blast radius — single-tenant first, then rollout.

### 4. Resolve

The IC calls resolution. Three conditions all must hold:

- Symptoms gone for at least 30 minutes (dashboards green).
- Root cause understood, even if the fix is a temporary mitigation.
- Customer comms sent: "this is fixed, here is what we know so far".

### 5. Post-mortem (within 5 business days, SEV-1/2; optional SEV-3)

Blameless. The template:

```md
# Post-mortem: <one-line title> — <YYYY-MM-DD>

## Summary
2-3 sentences. What happened, what users saw, total impact window.

## Timeline (UTC)
- HH:MM — first symptom observed
- HH:MM — incident declared
- HH:MM — mitigated
- HH:MM — resolved
- HH:MM — comms sent

## Impact
- Customers affected: ...
- Requests failed / dropped: ...
- Revenue exposure / SLA debit: ...
- Data loss: ...

## Root cause
What actually happened in the system. Not "human error" — the system
that allowed the human to make an error.

## What went well
Tools, processes, decisions that worked.

## What went badly
Specific. "Detection took 45 min because alert X didn't exist" — not
"we were slow to respond".

## Action items
| # | Action | Owner | Due |
|---|---|---|---|
| 1 | <thing> | @name | YYYY-MM-DD |
...
```

Action items must be tracked. A post-mortem with no follow-through is
performative.

## Customer comms templates

For SEV-1/2 with external impact, send three messages:

1. **Acknowledgement** (within 15 min of detect): "We're investigating
   reports of <X>. Status: investigating."
2. **Update** (every 30 min until resolved): "Update on the <X>
   incident: we've identified <Y> and are <Z>."
3. **Resolution**: "The <X> incident is resolved as of <time>. Root
   cause was <Y>. Full post-mortem to follow within 5 business days."

Send them. People forgive outages; they don't forgive silence.

## Backstop / when this runbook fails

If a SEV-1 is open for > 60 minutes with no mitigation in sight:

1. The IC asks for help — escalate, even at 03:00.
2. Consider rolling everything (every service, the DB) back to the
   last known good snapshot. Customer-impact-during-rollback is almost
   always better than ongoing customer impact during an unbounded
   debug session.
3. The on-call rota / escalation chain is `[YOU]` — Phase 3 work. Until
   it's defined, the project owner is the escalation.
