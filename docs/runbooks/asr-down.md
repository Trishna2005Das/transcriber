# Runbook: ASR service down

## Symptoms

- `asr_session_started_total` rate drops to zero on the Grafana ASR
  dashboard (`grafana/dashboards/transcriber-asr.json`).
- Users report WebSocket connections to `/ws/live` closing immediately.
- `curl http://<asr-host>:8000/metrics` returns connection-refused or
  5xx.
- Container log lines contain `streaming_model_loading` but never
  `streaming_model_loaded`.

## Triage (do these three first)

```bash
# 1. Is the container running?
docker compose -f docker/docker-compose.yml ps asr

# 2. What did the last 100 log lines say?
docker compose -f docker/docker-compose.yml logs --tail=100 asr

# 3. Can the service reach its model directory?
docker compose -f docker/docker-compose.yml exec asr ls -la /app/whisper-hinglish-ct2
```

The most common root cause is the model bind-mount being empty or
mounted at the wrong path. Look for `FileNotFoundError: Whisper model
directory not found at ...` in the logs — that's the explicit error
the bootstrap raises (`app/streaming/server.py:23`, `app/asr/model.py:18`).

## Fix paths

### A. Model missing or wrong path

```bash
# Confirm the host has the weights
ls -la whisper-hinglish-ct2/

# If absent, fetch them
WHISPER_MODEL_HF_REPO=trishnadas7897/whisper-hinglish-ct2 \
    python scripts/fetch_model.py
# or
WHISPER_MODEL_URL=https://.../whisper-hinglish-ct2.tar.gz \
WHISPER_MODEL_SHA256=<expected-hash> \
    python scripts/fetch_model.py

# Restart the container so it sees the new contents
docker compose -f docker/docker-compose.yml restart asr
```

### B. GPU not visible to the container

```bash
# On the host
nvidia-smi
# Inside the container
docker compose -f docker/docker-compose.yml exec asr nvidia-smi
```

If `nvidia-smi` works on the host but not in the container, the nvidia
container runtime isn't configured. Re-install `nvidia-container-toolkit`
on the host and `systemctl restart docker`. The `deploy.resources.devices`
block in `docker/docker-compose.yml` does the actual GPU reservation.

### C. CUDA OOM

```bash
docker compose -f docker/docker-compose.yml logs asr | grep -i "out of memory"
```

If positive: lower the compute type from `int8_float16` to `int8` via
`ASR_COMPUTE_TYPE=int8` in `.env`, restart. Persistent OOM means too
many concurrent sessions — temporarily lower
`ASR_MAX_CONCURRENT_PER_KEY` from 3 to 1 while you investigate.

### D. Auth gate misconfigured (looks like "rejects every client")

```bash
# Check what the service thinks of its keys
docker compose -f docker/docker-compose.yml exec asr \
    python scripts/manage_keys.py list

# Quick sanity: temporarily run with auth off (dev only)
# Edit docker/docker-compose.yml or .env: AUTH_DISABLED=true
# Restart, confirm WS connects, then re-enable + mint a key.
```

### E. Process crashed and didn't restart

```bash
docker compose -f docker/docker-compose.yml ps asr
```

If `restart: unless-stopped` is in compose (it is), Docker should
already be cycling it. If it's stuck in a restart loop, `docker compose
logs` will show the crash trace. Common crashers: missing CUDA libs
(rebuild image), missing Python deps (rebuild image), import-time
exception (read the trace).

## Verify

```bash
# Health proof
curl -fsS http://127.0.0.1:8000/metrics | head -5

# Auth gate proof (using a known-good key)
python - <<'PY'
import asyncio, os, websockets
async def main():
    async with websockets.connect(
        "ws://127.0.0.1:8000/ws/live",
        subprotocols=[f"bearer.{os.environ['TRANSCRIBER_API_KEY']}"],
    ) as ws:
        await ws.send(b"\x00" * 3200)  # 100 ms of silence
        print(await ws.recv())
asyncio.run(main())
PY

# Dashboard: asr_session_started_total starts climbing again.
```

## Backstop

If the playbook fails:

1. Capture `docker compose logs asr > /tmp/asr-failure-$(date +%s).log`.
2. Capture container `journalctl -u docker --since "30 minutes ago"`.
3. Roll the container back to the previous published image tag:
   `docker compose pull asr && docker compose up -d asr` after editing
   the image tag in compose to the previous `sha-<short>`.
4. Open a post-mortem doc following the template in
   [incident-response.md](incident-response.md).

Escalation path: `[YOU]` — on-call rota is not defined yet (runbook
§Phase 3). Until it is, ping the project owner directly.
