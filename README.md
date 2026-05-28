# Hinglish Live Transcription - Demo

Speak in Hindi, English, or both - get a live transcript in your
browser. Built as the public-facing demo for a larger Hinglish ASR
project; powered by Whisper Large v3 Turbo via [Groq](https://groq.com)
because Groq's hardware is 200× faster than self-hosting on a free
PaaS would ever be.

**🔗 Live demo:** _add the Vercel URL here once D-4.10 ships_

> _GIF / 10-second screen recording of the demo working goes here once
> recorded - drop it at `docs/demo.gif` and link with
> `![demo](docs/demo.gif)`._

---

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│  Browser (visitor)                                       │
│  ─ Vanilla HTML/CSS/JS served as static files            │
│  ─ Web Audio API: mic → Float32 PCM @ device rate        │
│  ─ Downsample to 16 kHz + WAV-encode in browser          │
│  ─ POST one WAV chunk every ~3 s                         │
└────────────┬─────────────────────────────────────────────┘
             │  POST /api/transcribe (audio/wav)
             ▼
┌──────────────────────────────────────────────────────────┐
│  Vercel Node serverless function (api/transcribe.js)     │
│  ─ Reads raw WAV body (cap 4 MB)                         │
│  ─ Per-IP rate limit + hallucination filter              │
│  ─ Forwards to Groq Whisper API                          │
│  ─ Returns {"text": "..."} JSON                          │
└────────────┬─────────────────────────────────────────────┘
             │  HTTPS POST
             ▼
┌──────────────────────────────────────────────────────────┐
│  Groq Cloud - whisper-large-v3-turbo                     │
│  ─ 216× real-time, ~150 ms for 5 s of audio              │
│  ─ Free tier: 2 000 requests/day, no credit card         │
└──────────────────────────────────────────────────────────┘
```

No model weights ship with this repo. The function is a thin Node
endpoint with zero runtime dependencies (Node 20's built-in `fetch`
and `FormData` cover everything) and a sub-2 s cold start.

> **Why HTTP and not WebSocket?** Vercel Node serverless terminates
> WebSocket upgrade requests at the edge - they never reach the
> function. WS over Vercel needs the Edge runtime (different API) or
> Fluid Compute (beta). HTTP POST per 3-second chunk is simpler, runs
> on any host, and the UX is indistinguishable for a per-chunk demo.

## Layout

```
transcriber/                       # repo root, demo branch
├── api/
│   ├── transcribe.js               # POST → Groq Whisper proxy
│   └── health.js                   # liveness + warm-up endpoint
├── frontend/
│   ├── index.html
│   ├── app.js                      # mic capture, downsample, WAV encode, POST
│   └── style.css                   # gradient bg, glass card, waveform viz
├── public/                         # built frontend (gitignored, made by `make build`)
├── package.json                    # zero runtime deps
├── vercel.json                     # buildCommand + maxDuration: 15
├── Makefile                        # build / dev / clean
├── BRANCH_PURPOSE.md               # why this branch exists; do-not-merge notice
├── .env.example
└── README.md
```

## Run locally

Prereqs: Node 20+, the [Vercel CLI](https://vercel.com/docs/cli)
(`npm i -g vercel`), and a free [Groq](https://console.groq.com/) API
key.

```bash
make install              # npm install
cp .env.example .env      # then fill in GROQ_API_KEY
make dev                  # launches `vercel dev` at http://localhost:3000
```

Open the URL, click **Start recording**, speak. The first request
warms the Lambda (~1–2 s); subsequent requests are ~300 ms per
3-second segment.

## Deploy

`[OPS]`-flagged steps from the runbook -
see [`Documentation/HINGLISH_DEMO_BRANCH_RUNBOOK.md`](https://github.com/trishnadas7897/transcriber/blob/develop/Documentation/HINGLISH_DEMO_BRANCH_RUNBOOK.md)
on the `develop` branch for the full sequence:

1. Sign up at [console.groq.com](https://console.groq.com), mint an
   API key.
2. Sign up at [vercel.com](https://vercel.com), import this repo.
3. **Set the Vercel production branch to `demo`** (not `main`). This
   prevents the production stack on `develop` from ever deploying here.
4. Add `GROQ_API_KEY` as a Vercel env var (Production, Preview,
   Development - all three).
5. Deploy. First deploy may take a minute while Vercel installs `ws`.

## Limits

- **60 seconds per session.** The WebSocket handler closes the
  connection at the cap. Refresh to start a new one.
- **5 sessions per IP per hour.** In-memory rate limit - sufficient
  for "recruiter clicks the demo," not for a public abuse target.
- **~2 000 transcriptions per day** shared across all visitors
  (the Groq free-tier ceiling). When hit, the UI surfaces
  "Demo daily quota reached" instead of failing silently.
- **English / Hindi / Hinglish only.** Language auto-detected; no
  manual override.
- **No persistence.** Transcripts live in browser memory; refresh and
  they're gone. Deliberate - this is a demo, not a meeting recorder.

## Two branches, one repo

| Branch | Purpose | Architecture |
|---|---|---|
| **[`develop`](https://github.com/trishnadas7897/transcriber/tree/develop)** | Production reference architecture - what I'd ship to paying customers | Multi-tenant Postgres + RLS, structured logging, Prometheus + Grafana dashboards, GitHub Actions CI/CD to GHCR, on-call runbooks, GPU-hosted fine-tuned Hinglish Whisper + Gemini agent + Coqui TTS |
| **`demo` (this branch)** | Public live URL on the resume | Vercel Node proxy + Groq Whisper API + vanilla JS frontend, ₹0/month |

They never merge. Why? They're different products. The production
branch needs a GPU and a database; the demo needs to fit in a free
Vercel project. See [`BRANCH_PURPOSE.md`](BRANCH_PURPOSE.md) for the
"do not merge" details.

The deeper plans:

- Production roadmap: [`Documentation/HINGLISH_ASR_SAAS_RUNBOOK.md`](https://github.com/trishnadas7897/transcriber/blob/develop/Documentation/HINGLISH_ASR_SAAS_RUNBOOK.md)
- Demo-branch runbook (this branch's blueprint): [`Documentation/HINGLISH_DEMO_BRANCH_RUNBOOK.md`](https://github.com/trishnadas7897/transcriber/blob/develop/Documentation/HINGLISH_DEMO_BRANCH_RUNBOOK.md)

## Why Groq and not self-hosted Whisper?

Honest answer: this is a recruiter-facing demo, not a research artifact.
Self-hosting Whisper on a free PaaS gives cold starts measured in
minutes and per-chunk latency measured in seconds. Groq gives
sub-second latency for free, no credit card, no DevOps.

The fine-tuned Hinglish Whisper model that the production branch loads
is on the `develop` side - see the project-context doc on that branch
for the architecture. Live transcription via Groq is the right tool for
the demo job; the fine-tune is a research deliverable shown via
WER benchmarks (`benchmark/` on `develop`), not a live URL.

## Credits

- [Groq](https://groq.com) - hardware that makes Whisper Large v3 Turbo
  feel real-time.
- [OpenAI Whisper](https://github.com/openai/whisper) - the underlying
  model.
- Built with [`ws`](https://github.com/websockets/ws) and the Web
  Audio API.
