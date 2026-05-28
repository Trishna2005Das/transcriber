# `demo` branch

This branch is intentionally a different product from `develop`.

- **Audience:** recruiters clicking a resume link.
- **Constraint:** ₹0/month, no credit card, no GPU, no model weights.
- **Architecture:** Vercel-hosted Node HTTP proxy (`/api/transcribe`) +
  vanilla JS frontend that POSTs 3-second WAV chunks; Groq Whisper API
  (`whisper-large-v3-turbo`) for inference. No WebSockets - Vercel
  Node serverless doesn't support WS upgrades.
- **Non-goals:** Hinglish-tuned model, TTS, agent loop, multi-tenancy,
  persistence, observability stack.
- **DO NOT merge `develop` into this branch. DO NOT merge this into
  `develop`.**
- **DO NOT cherry-pick the agent loop, `gemini_brain`, `tts_server`, or
  `whisper-hinglish-ct2` references from `develop`.**

If `develop` ships features that the demo should adopt (e.g., a UI
improvement), port them by hand, not by merge.

## Why two branches

`develop` is the production architecture: multi-tenant, GPU-hosted
Hinglish ASR + Gemini agent + Coqui TTS, structured logging,
Prometheus + Grafana, Postgres + RLS, CI/CD to GHCR, runbooks for the
on-call. That stack costs real money to run and needs a GPU to be
interesting.

`demo` is what fits on a recruiter's screen at ₹0/month: a single
clickable URL that listens, transcribes, and shows text. The compute
runs on Groq's hardware via a thin Node proxy; this repo hosts the
proxy + the frontend, nothing else.

Two branches because they answer different questions:

- `develop` answers "could you architect a production voice product?"
- `demo` answers "have you shipped anything?"

Both answers matter. Merging them would turn each into a worse version
of itself.

## Full plan

See `Documentation/HINGLISH_DEMO_BRANCH_RUNBOOK.md` on the `develop`
branch for the full phased plan that produced this branch. It lives
on `develop` so the two runbooks (production + demo) share one source
of truth.
