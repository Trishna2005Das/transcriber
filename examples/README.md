# Examples

| File | What it shows |
|---|---|
| [curl.sh](curl.sh) | Mint a key (or pick one up from env), call `/health`, call `/speak`, peek at `/metrics`. Bash-only, no Python deps. |
| [python_client.py](python_client.py) | Async streaming demo: pipes a 16 kHz WAV (or 3 s of silence) into `/ws/live`, prints the live transcript, then calls `/speak` and saves the response. |

Both assume the docker-compose stack is up:

```bash
docker compose -f docker/docker-compose.yml up -d
```

The Python example needs `httpx`, `websockets`, and `numpy` — all
already in the core `pip install -e .` install.

See [API.md](../API.md) for the full protocol reference.
