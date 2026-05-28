# Hinglish Live Transcription

Real-time speech-to-text for the way Indians actually speak. Hindi, English, or the messy mix in between. Built by [Trishna Das](https://trishnadas7897.github.io) as the public face of a deeper Hinglish ASR research project.

**Live demo:** [transcriber.cyrussaas.com](https://transcriber.cyrussaas.com)

> Visiting [trishnadas7897.github.io/transcriber](https://trishnadas7897.github.io/transcriber) bounces you here too.

## What you see

A single-page web app that captures your microphone, streams 16 kHz mono PCM to a Node WebSocket server, which forwards 3-second WAV segments to Groq's Whisper Large v3 (with `language=hi` + a Hinglish biasing prompt, then server-side romanisation), and streams the Roman text back. Each new word fades in as it arrives. A canvas FFT visualiser shows the live audio behind the transcript.

It deliberately matches the visual language of trishna's [portfolio](https://trishnadas7897.github.io) - deep navy + champagne gold, the same Inter / JetBrains Mono pairing, the same easing curves - so the click from `/transcriber` to the live demo feels like one product.

## Architecture

```
+----------------------------------------------+
|  Browser - transcriber.cyrussaas.com         |
|  (Vercel: static frontend only)              |
+--------------------------+-------------------+
                           |  WebSocket (wss)
                           v
+----------------------------------------------+
|  transcriber-api-6122.onrender.com           |
|  (Render free tier: Node + ws + express)     |
|  - 60s session cap, per-IP rate limit        |
|  - sleeps after 15 min idle (warm-up handled |
|    transparently by the frontend on load)    |
+--------------------------+-------------------+
                           |  HTTPS
                           v
+----------------------------------------------+
|  Groq Cloud - whisper-large-v3               |
|  Hindi-forced, Hinglish prompt, romanised    |
+----------------------------------------------+
```

Why this shape and not "everything on Vercel"? Vercel's Node serverless terminates WebSocket upgrades at the edge - the function process dies before the first audio frame arrives. Render's free tier runs a persistent process, supports WebSockets natively, and gives ~80-100 ms RTT from India when deployed in Singapore.

## Stack

| Layer | Choice |
| --- | --- |
| Frontend | Vanilla JS, Web Audio API, Canvas visualiser |
| Hosting (frontend) | Vercel free tier |
| WebSocket server | Node 20, `ws`, `express` for `/api/health` |
| Hosting (backend) | Render free tier (Singapore) |
| ASR | Groq Whisper Large v3 (`language=hi` + Hinglish prompt) |
| Romanisation | `@indic-tools/hindi-transliterate` (Hunterian casual, server-side) |
| Domain | Hostinger DNS, Vercel CNAME |

## Limits

- 60 seconds per session
- 5 sessions per IP per hour
- ~2 000 daily transcriptions shared across all visitors (Groq free-tier quota)
- ~30-60 s cold start after 15 min idle, shown in the UI as "Warming up the model"

## Repo layout

```
transcriber/                       # demo branch
+-- server/                        # Render-hosted Node WS server
|   +-- index.js                   # express + ws.handleUpgrade
|   +-- ws_handler.js              # per-connection lifecycle
|   +-- groq.js                    # Groq client
|   +-- audio.js                   # WAV encoder
|   +-- rate_limit.js              # per-IP bucket
|   +-- hallucination_filter.js
|   +-- package.json
|   +-- Dockerfile
+-- frontend/                      # source for public/
|   +-- index.html
|   +-- app.js                     # state machine, viz, warm-up, WS
|   +-- style.css
|   +-- tokens.css                 # design tokens (matches portfolio)
+-- public/                        # built by `make build` for Vercel
+-- render.yaml                    # Render Blueprint
+-- vercel.json                    # static-only routing
+-- package.json                   # root scripts (build, dev)
+-- Makefile
+-- BRANCH_PURPOSE.md
+-- README.md
```

## Run locally

Two halves, two terminals.

```bash
# Terminal 1 - backend on :8080
make install-server
cp server/.env.example server/.env  # add your GROQ_API_KEY
make dev-server

# Terminal 2 - frontend on :8000
make build
make dev
# then in index.html set window.TRANSCRIBER_API_BASE = 'http://localhost:8080'
```

## Deploy

`[OPS]` steps (not in this repo) per the runbook on the `develop` branch:

1. `console.groq.com` - mint an API key (free, no card).
2. `render.com` - Blueprint deploy from `demo` branch, set `GROQ_API_KEY` as a Render secret. Verify `https://transcriber-api-6122.onrender.com/api/health` returns `{"status":"ok"}`. (Render appends a suffix when the base name is taken; the live service is `transcriber-api-6122`.)
3. `cron-job.org` - 14-minute keepalive ping on the health endpoint to mask Render free's 15-minute idle sleep.
4. Vercel - import this repo on `demo` branch, build command `npm run build`, output directory `public`, no env vars required.
5. Hostinger - CNAME `transcriber` -> `cname.vercel-dns.com`; add `transcriber.cyrussaas.com` in Vercel's Domains tab and wait for the Let's Encrypt cert.

## Why this branch is intentionally tiny

The production architecture for the same idea - multi-tenant Postgres with row-level security, structured logging, Prometheus, Grafana dashboards, GitHub Actions CI/CD to GHCR, on-call runbooks for ASR-down + key-rotation + DB migrations + incident response - lives on the [`develop`](https://github.com/trishnadas7897/transcriber/tree/develop) branch. Don't merge the two; each is a different product for a different audience. See `BRANCH_PURPOSE.md`.

## Credits

[Groq](https://groq.com) - hardware that makes Whisper Large v3 feel real-time. [OpenAI Whisper](https://github.com/openai/whisper) - the underlying model. [`@indic-tools/hindi-transliterate`](https://www.npmjs.com/package/@indic-tools/hindi-transliterate) for the Devanagari -> Roman pass. Built with Web Audio API + `ws` and a lot of opinions about what a recruiter-facing demo should not be.
