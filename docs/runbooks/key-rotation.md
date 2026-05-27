# Runbook: API key & secret rotation

Three scenarios:

1. A `tx_*` integration key was leaked or compromised.
2. The Gemini API key was leaked (see commits `f67f73d` and `d4ee5d4`
   in repo history — already a known incident).
3. Scheduled rotation (every 90 days for any long-lived key).

## 1. Transcriber API key (`tx_*`)

### Symptoms

- Unexpected traffic from an unknown source on a key.
- Spike in `tts_rate_limited_total{key_id="..."}` or
  `asr_session_started_total{key_id="..."}` from a key that should be
  quiet.
- Customer reports their key ended up in a public repo / Slack / log.

### Triage

```bash
# Who is this key?
docker compose -f docker/docker-compose.yml exec asr \
    python scripts/manage_keys.py list | jq '.[] | select(.key_id=="<id>")'

# Recent usage (logs are JSON; pull last hour)
docker compose -f docker/docker-compose.yml logs --since=1h asr tts \
    | jq -r 'select(.key_id=="<id>")'
```

### Fix

```bash
# 1. Revoke the compromised key immediately. ASR/TTS will reject it on
#    next request (the verify_plaintext lookup filters revoked rows).
docker compose -f docker/docker-compose.yml exec asr \
    python scripts/manage_keys.py revoke --key-id <id>

# 2. Mint a replacement.
docker compose -f docker/docker-compose.yml exec asr \
    python scripts/manage_keys.py issue --name "<original-name>-rotated" \
        --scopes asr,tts

# 3. Deliver the new plaintext via the same out-of-band channel you
#    used last time. NEVER paste a key into a ticket comment, Slack
#    channel, PR description, or chat log.
```

### Verify

```bash
# Old key returns 401
curl -i -H "Authorization: Bearer <old-key>" \
    -d '{"text":"x"}' -H "content-type: application/json" \
    http://<tts-host>:8001/speak

# New key returns 200
curl -i -H "Authorization: Bearer <new-key>" \
    -d '{"text":"hi"}' -H "content-type: application/json" \
    http://<tts-host>:8001/speak
```

## 2. Gemini API key

### Symptoms

- The key shows up in a `git log -p -- .env`-style search of a public
  branch (already true for `f67f73d` / `d4ee5d4`).
- Google AI Studio dashboard shows abnormal usage.
- 4xx error spike from `gemini_api_error` events.

### Fix

1. **Rotate at the provider first.**
   - https://aistudio.google.com/apikey → revoke the old key, create a
     new one with the same project.

2. **Update the runtime.**
   ```bash
   # In .env on every host running the agent
   GEMINI_API_KEY=<new-value>

   # Restart processes that read .env at startup
   docker compose -f docker/docker-compose.yml restart asr tts
   ```

3. **Stop the bleeding in repo state.**
   - Confirm `.env` is in `.gitignore` (it is, since commit 49b92b9).
   - Confirm `.env` is no longer tracked:
     ```bash
     git ls-files .env
     # ← should output nothing
     ```
   - For *history* removal of the old leaked key:
     ```bash
     git filter-repo --path .env --invert-paths
     ```
     This is destructive. Coordinate with everyone who has the repo
     cloned — they'll need to re-clone or `git fetch origin && git
     reset --hard origin/develop`. `[YOU]` decision per Phase 0
     §HARDEN-0.1.

4. **Notify Google** (optional but recommended) — file an abuse report
   if you suspect the key was actively misused; Google's billing
   protection will sometimes refund quota burned by abuse.

### Verify

```bash
# Hit the live model, see a non-error response
docker compose exec asr python -c "
from app.gemini_brain import generate_reply
print(generate_reply([{'role':'user','content':'say ok'}]))
"
```

## 3. Scheduled rotation (every 90 days)

```bash
# For each long-lived key listed here:
docker compose exec asr python scripts/manage_keys.py list

# Step A — issue the new one, share with the integration team.
# Step B — wait for confirmation that the new one is in use (look at
#          `last_used_at` on the new key).
# Step C — revoke the old one.
docker compose exec asr python scripts/manage_keys.py revoke --key-id <old-id>
```

Argon2id hashing in `app/auth.py` makes brute-forcing leaked keys
expensive (~50 ms per attempt) but not impossible. The 90-day window
caps blast radius.

## Backstop

- A revoke that didn't take (key still works) → check that
  `revoked_at IS NOT NULL` in the `api_keys` row, restart the service
  so any in-process cache clears. (There is no cache today, but if one
  lands later, it's the prime suspect.)
- If Gemini billing is bleeding faster than you can rotate → temporarily
  set `AUTH_DISABLED=false` AND `GEMINI_API_KEY=invalid` to fail-fast at
  startup. Users see 5xx; better than a $5k bill.
- Capture: which key, who reported it, time-to-revoke, downstream
  customers notified.
