# Hinglish ASR → SaaS Runbook

**Repo:** `Trishna2005Das/transcriber`
**HEAD branch:** `text-to-voice-reply` (b5abbe2)
**Target executor:** Claude Code, local
**Owner:** you (Trishna)

This runbook is partitioned into three execution tracks (HARDEN, PRODUCTIZE, GTM) layered over four phases. Phases gate each other — do not skip ahead. The `[CC]` prefix marks tickets Claude Code can execute directly; `[YOU]` marks decisions or interviews only you can do; `[OPS]` marks infra/account work.

---

## 0. The strategic gate (read before any code is written)

The single most important question you have not answered, and which determines whether the rest of this runbook is worth executing:

**Is your wedge raw ASR accuracy, or the agent loop?**

If raw Hinglish ASR: you are competing with Sarvam AI, Reverie, Gnani, Deepgram (Nova-3 supports Hindi), AssemblyAI, plus open-source Whisper-large-v3 which most teams can self-host. Your edge has to be measurable WER on a Hinglish benchmark, not vibes. Without a benchmark, you have no story.

If the agent loop (ASR → LLM → TTS, low-latency, Hinglish-native): you are in a thinner field. The product is "voice agent for Indian SMEs/BPOs," not "transcription API." Competitors here are Bolna, Vapi, Retell — none Hinglish-first to my knowledge as of early 2026, but verify.

**Decision required before Phase 1:**

- `[YOU]` Pick: **API-first ASR/transcription** OR **vertical voice agent product**. The codebase currently leans agent. Don't fight the codebase unless you have conviction.
- `[YOU]` If you pick agent: which vertical first? Sales coaching, BPO QA, healthcare intake, lead-qual outbound? Pick *one* for the first 6 months.
- `[YOU]` Build vs. wrap test: spend 2 days running Sarvam's `saarika-v2` API on 20 of your hardest Hinglish audio samples. If their WER beats your `whisper-hinglish-ct2` by >5 points, you should wrap them and focus the agent loop as your differentiator. If yours wins, you have a moat worth building.

Until this gate is closed, Phase 1 work is fine (it's hardening you need anyway), but Phase 2 (multi-tenant productization) should not start.

---

## Phase 0 — Stop the bleeding (Week 1)

Goal: repo is safe to push, runs reproducibly on one machine, you can demo it without praying.

### HARDEN-0.1 — Secrets and history `[YOU]`
You said you'd handle this separately. Two notes the runbook depends on:
- The runbook assumes the Gemini key in commits `f67f73d` and `d4ee5d4` is **rotated and dead** before any further pushes.
- Add `.env`, `*.db`, `whisper-hinglish-ct2/`, `venv/`, `env_tts/`, `__pycache__/`, `*.pyc`, `samples/*.wav` to `.gitignore` *before* the next commit, regardless of whether history is cleaned. This prevents the next leak.

### HARDEN-0.2 — Kill the dead branches `[CC]`
After confirming `git log extensions ^text-to-voice-reply` and the same for `extensions-tts` both return empty (the audit doc already confirmed this):

```bash
git branch -D extensions extensions-tts
git push origin --delete extensions extensions-tts
```

One source of truth: `main` (stable Phase-1 ASR) and `text-to-voice-reply` (HEAD, agent loop). Rename `text-to-voice-reply` to `develop` while you're at it — the branch name is a feature description, which dates badly.

### HARDEN-0.3 — Dependency hygiene `[CC]`
The two-venv setup (`venv` + `env_tts`) is reproducibility poison. Consolidate:

1. Create `pyproject.toml` (or one pinned `requirements.txt` with hashes) with three extras: `[asr]`, `[tts]`, `[agent]`. Single venv, optional install groups.
2. Pin everything. The unpinned `torch`, `fastapi`, `uvicorn`, `numpy`, `librosa`, `google-generativeai` set is a time bomb — `pip install` next month will pull breaking changes.
3. Decide between `google-generativeai` (legacy) and `google-genai` (new SDK that `gemini_brain.py` actually imports). Drop the one you don't use. Pin the survivor.
4. Lockfile: use `uv` or `pip-tools` to generate `requirements.lock` with hashes. Commit it.

Acceptance: `uv sync` (or `pip install -r requirements.lock`) on a fresh machine produces a working venv. Document in `README.md`.

### HARDEN-0.4 — Make the thing actually run on Linux `[CC]`
The audit listed these blockers; fix in this order:

1. **Whisper model directory.** Add a `make download-model` target (or `scripts/fetch_model.py`) that pulls `whisper-hinglish-ct2/` from a release artifact or HuggingFace repo. Do *not* commit the weights to git — use Git LFS if you must, but a download script is cleaner. Add the directory to `.gitignore`.
2. **Hardcoded Windows eSpeak path in `app/tts_server.py:10`.** Replace with:
   ```python
   import shutil
   espeak_path = shutil.which("espeak-ng") or shutil.which("espeak")
   if not espeak_path:
       raise RuntimeError("espeak-ng not found on PATH. Install: apt install espeak-ng / brew install espeak")
   ```
   No `os.environ["PATH"] = ...` mutation. If you absolutely need Windows support, branch on `platform.system()`.
3. **Missing sample WAV in `app/test_local.py:41`.** Either commit a small fixture (`tests/fixtures/sample_short.wav`, < 1 MB) or skip the test if absent (`pytest.skip`). Don't reference paths that don't exist.
4. **`run.sh` health-check.** The `sleep 5 && hope` pattern is fragile. Replace with:
   ```bash
   wait_for_port() {
     local port=$1 timeout=${2:-30}
     for i in $(seq 1 $timeout); do
       nc -z localhost $port 2>/dev/null && return 0
       sleep 1
     done
     return 1
   }
   wait_for_port 8000 || { echo "ASR failed"; exit 1; }
   wait_for_port 8001 || { echo "TTS failed"; exit 1; }
   ```
   Also add a `trap 'kill $ASR_PID $TTS_PID 2>/dev/null' EXIT INT TERM` so crashes don't orphan processes.

### HARDEN-0.5 — Fix the `run_agent.py` deadlock `[CC]`
The audit caught this: if TTS returns `None`, `playback_end_time` never sets and `processing=True` sticks. The agent goes catatonic.

Wrap the playback path:
```python
try:
    audio = await tts_client.speak(text, timeout=10.0)
    if audio is None or len(audio) == 0:
        logger.warning("TTS returned empty; skipping playback")
        playback_end_time = time.monotonic()  # release the lock
        return
    # ... normal play path
finally:
    processing = False
    playback_end_time = playback_end_time or time.monotonic()
```
The invariant: `processing=True` must always pair with a `processing=False` reset in `finally`. No exception path should leak the flag.

### HARDEN-0.6 — Replace `print()` with structured logging `[CC]`
Use `structlog` or stdlib `logging` with JSON formatter. Every log line needs: timestamp, level, module, session_id (if applicable), event. This is the foundation for Phase 1's observability. Don't skip it because "print works for now" — debugging silent failures in production is the #1 cost driver, and you have no visibility right now.

Specific replacements:
- `app/asr/model.py` mel-patch log → `logger.warning("mel_filter_mismatch_patched", from_mels=80, to_mels=128)`
- `gemini_brain.py` conversation events → structured with `session_id`
- ASR transcription frames → log `partial` vs `commit` events with audio_ms, text_len, latency_ms

### HARDEN-0.7 — Bound the SQLite growth `[CC]`
`gemini_brain.py` trims to last 10 messages in memory but writes `conversation_text` blob unbounded. Two options:

- **Short term:** add a `messages` table with `(session_id, role, content, ts, tokens)` rows, retire the blob. Add an index on `session_id, ts`.
- **Then:** add a retention policy — last 30 days, or N most recent sessions per tenant when you go multi-tenant.

This becomes load-bearing in Phase 2; if you defer, the migration gets ugly. Do it now while data is throwaway.

### HARDEN-0.8 — Tame the mic sensitivity band-aid `[CC]`
`SILENCE_ENERGY = 0.0002` (down from `0.005`) is the audit's "mic not working" band-aid. The root cause is almost certainly:
- inconsistent input gain across mics, or
- DC offset / noise floor not being removed before energy calc.

Real fix: compute energy on a high-pass-filtered signal (cutoff ~80 Hz), and use **adaptive thresholding** — track a rolling noise floor for the first 500 ms of the session, set `silence_threshold = noise_floor * 3.0`. This is ~30 lines and removes a permanent class of bug. The constant lives in config, but it should never need to be changed per-device again.

Also: `test_mic.py` still references the old `0.005` value. Either update or delete the file; stale tests are worse than no tests.

---

**Phase 0 exit criteria:**
- `[ ]` Fresh clone + `uv sync` + `make download-model` + `./run.sh` → working end-to-end on a Linux box you've never used before
- `[ ]` All logs structured JSON with session_id
- `[ ]` No process orphans, no deadlocks, no hardcoded paths
- `[ ]` `.env` not in git index, history rewritten (your separate workstream)
- `[ ]` Strategic gate (§0) closed in writing — wedge picked, vertical picked or N/A

If any box unchecked, do **not** start Phase 1.

---

## Phase 1 — Single-tenant deployable (Weeks 2-4)

Goal: one customer can use the product in their own account. Not multi-tenant yet — that's Phase 2. This is "could I sell a managed deployment to one design partner."

### HARDEN-1.1 — AuthN on every WebSocket and HTTP endpoint `[CC]`
Right now `0.0.0.0:8000` (ASR) and `0.0.0.0:8001` (TTS) are wide open. Anyone on the network can drain your GPU and your Gemini quota.

Implementation:
1. Generate API keys per service-caller. Store hash (argon2id) in SQLite `api_keys` table: `(key_id, key_hash, name, created_at, last_used_at, scope)`.
2. Add a FastAPI dependency `verify_api_key` that checks `Authorization: Bearer <key>` against the table. Apply to every route and WebSocket.
3. WebSocket auth: accept token via subprotocol or first message — query strings leak into logs. Reject within 5 seconds of connect if no valid auth.
4. Rate-limit per key. Use `slowapi` or a simple token bucket in Redis (worth introducing Redis now if you're going to need it Phase 2 anyway).

Note: this is **not** customer-facing auth yet (no JWT, no OAuth, no user accounts). It's "key per integration" — enough for one design partner.

### HARDEN-1.2 — Input validation and limits `[CC]`
- TTS `/speak`: cap text at 2000 chars, reject HTML/control chars, timeout 15s per request.
- ASR WebSocket: cap session length (10 min default), cap concurrent sessions per key (3), cap inbound bandwidth (16 kHz × 16-bit × 1 ch = 32 KB/s — drop frames if rate exceeded).
- All limits in config, all enforced server-side, all logged with the key_id when triggered.

### HARDEN-1.3 — Observability stack `[OPS][CC]`
You cannot run a SaaS without this. Pick the cheap tier:

- **Metrics:** Prometheus (self-hosted) or Grafana Cloud free tier. Instrument: `asr_session_started`, `asr_transcription_latency_ms` (histogram), `gemini_tokens_used` (counter, labeled by session), `tts_latency_ms`, `gpu_util` (from `nvidia-smi exporter`).
- **Tracing:** OpenTelemetry → Tempo/Jaeger. Trace one full turn: mic → ASR → LLM → TTS. Latency budget will live here.
- **Logs:** ship JSON logs to Loki or a managed equivalent (Better Stack, Axiom — both have free tiers under low volume).
- **Alerts:** GPU OOM, ASR latency p99 > 2s, Gemini 5xx rate > 5%, disk > 80%.

Budget: < $50/mo on free/hobby tiers until you have paying users. Don't pay for Datadog yet.

### PRODUCT-1.1 — Latency budget, written down `[YOU][CC]`
Voice products live and die on latency. For a turn-based agent (user speaks → agent responds), the *perceived* response time should be < 1.5s from end-of-user-speech to first-TTS-audio-byte. Budget:

| Stage | Budget (ms) | Notes |
|---|---|---|
| VAD endpointing | 200 | Trade-off vs barge-in correctness |
| ASR final pass | 300 | `faster-whisper` on a T4 doing 5s of audio |
| LLM TTFT (Gemini) | 600 | Streaming; budget is to first token |
| TTS first chunk | 200 | Streaming TTS or low-latency Coqui |
| Network + jitter | 200 | |
| **Total** | **1500** | |

Without streaming end-to-end, you cannot hit this. Add streaming TTS (Coqui can do it; or evaluate ElevenLabs Flash, Cartesia Sonic for hosted) and streaming LLM responses (Gemini supports it). Instrument every leg with tracing from §1.3.

### PRODUCT-1.2 — Containerize `[CC]`
Two services, two images:

```
docker/
├── asr.Dockerfile     # CUDA base, Python, faster-whisper, model baked in or mounted
├── tts.Dockerfile     # espeak-ng, Coqui TTS
└── docker-compose.yml # local dev: asr + tts + redis + postgres
```

Decisions:
- ASR image needs CUDA. Base on `nvidia/cuda:12.3.0-cudnn9-runtime-ubuntu22.04`. Image will be 4-6 GB; that's the cost of admission.
- Model weights: don't bake into the image (slow rebuilds, fat registry). Mount as a volume from a pre-warmed location, or pull from object storage on container start with a content-hash check.
- TTS doesn't need GPU for Coqui VITS-small. Keep it CPU-only — cheaper and you can scale it independently.
- Use multi-stage builds. Final stage no build tools.

### PRODUCT-1.3 — Pick a cloud and deploy `[YOU][OPS]`
For Indian customer base, latency matters: deploy in `ap-south-1` (Mumbai). Options:

- **Cheap:** RunPod / Lambda Labs for GPU; one box, one tenant, no autoscaling. ~$0.30-0.50/hr for a T4 or RTX 4090. Good for first 1-3 design partners.
- **Reasonable:** AWS `g5.xlarge` (A10G, ~$1/hr in Mumbai) + ECS. You get IAM, VPC, Route53, ALB. Heavier ops, but real.
- **Avoid for now:** GKE/EKS with autoscaling and spot GPUs — overengineered for Phase 1.

Suggested: start on RunPod for design partners, migrate to AWS Mumbai when you sign your second paying customer.

### PRODUCT-1.4 — Pricing model spike (numbers on paper, not prod) `[YOU]`
Even at Phase 1, you need a number. Three industry models:

1. **Per-minute transcription** (Deepgram, AssemblyAI). Deepgram Nova-3 ~$0.0043/min streaming. To match and have margin, you'd want $0.005-0.008/min retail at 50-70% gross margin. Your GPU cost on a g5.xlarge running ~5 concurrent streams: ~$1/hr ÷ 300 min of audio/hr = $0.0033/min raw infra. Margin works.
2. **Per-conversation / per-call** (voice agent vendors). $0.05-0.15 per call, includes ASR+LLM+TTS. Easier to sell to non-technical buyers ("₹5 per call").
3. **Seat-based SaaS** (vertical: sales coaching, meeting notes). ₹2000-5000/user/month. Doesn't scale linearly with usage — protects you from heavy users.

For Indian SME / BPO market, model 2 or 3 wins. Per-minute confuses non-technical buyers and races to the bottom against Sarvam.

`[YOU]` Pick one model and put it on a one-page sheet. Test it on 5 prospects.

### GTM-1.1 — Three customer segments, one experiment each `[YOU]`
You said "all three" segments. Treat them as three parallel discovery experiments, not three product lines. Run for 4 weeks, pick the winner.

| Segment | Hypothesis | Experiment | Kill criterion |
|---|---|---|---|
| Indian SMEs / BPOs | Hinglish call QA is painful, manual, and 10x cheaper to automate | 15 cold outreaches to BPO ops heads (LinkedIn). Offer free pilot on 100 calls. Measure: how many take the meeting, how many do the pilot. | < 3 meetings or < 1 pilot accepted in 4 weeks |
| Developer API | Hinglish-native ASR API beats Sarvam/Deepgram on a benchmark | Build a public benchmark page: your WER vs Sarvam vs Whisper-large-v3 on 50 audio samples. Post to HN, r/IndiaSpeaks, dev.to. | < 50 signups / < 5 paid trials in 4 weeks |
| Vertical SaaS (pick one: sales coaching is easiest) | SMB sales teams will pay ₹3k/seat/mo for Hinglish call recording + AI scorecards | 20 outreaches to sales managers at D2C / SaaS startups in Bangalore/Mumbai. Demo the agent. | < 2 LOIs / paid pilots in 4 weeks |

`[YOU]` Pick the winner at week 4. Cut the other two from the roadmap. Resist the urge to keep all three "warm" — you cannot ship three positionings with one founder.

### GTM-1.2 — Build the Hinglish WER benchmark `[CC][YOU]`
Regardless of which segment wins, you need this. It is the single most defensible asset you can build cheaply.

1. `[YOU]` Curate 50-100 Hinglish audio samples across noise conditions: clean studio, call-center landline quality (8 kHz), mobile speakerphone, code-switching density (low / med / high). 30s-2min each. Get human transcriptions (Rev.ai or domain experts you trust).
2. `[CC]` Write `benchmark/run.py` that runs each sample through: your model, Sarvam saarika-v2, Deepgram Nova-3 Hindi, Whisper-large-v3 baseline. Compute WER, CER, code-switch accuracy.
3. `[CC]` Publish results (with caveats) on a `/benchmark` page. If you win on > 60% of samples, that's a story. If you lose, you learn early that wrapping Sarvam is the right path.

### GTM-1.3 — Pricing experiments `[YOU]`
For the segment you picked in §GTM-1.1, run actual pricing conversations. Three prospects per price point:

- For BPO QA: ₹5/call, ₹10/call, ₹15/call. Which gets "yes, when can we start" vs "let me think"?
- For dev API: $0.005/min, $0.008/min, $0.012/min. Watch where conversion drops.
- For sales coaching: ₹2k, ₹3.5k, ₹5k per seat/month. Same.

Document objections. The objection that repeats across 3 prospects is real.

---

**Phase 1 exit criteria:**
- `[ ]` One design partner using the product in production (their definition of production, not yours)
- `[ ]` p95 turn latency < 2s end-to-end, measured and graphed
- `[ ]` Auth, rate limits, input caps, structured logs, metrics on every service
- `[ ]` Benchmark published with at least 50 samples
- `[ ]` Wedge decision (§0) confirmed by market signal, not gut

---

## Phase 2 — Multi-tenant SaaS (Months 2-4)

Goal: self-serve signup, multiple tenants isolated from each other, billing wired, you can sleep without your phone ringing.

### PRODUCT-2.1 — Tenancy model `[YOU][CC]`
Three patterns; pick one explicitly:

1. **Pooled (shared infra, row-level isolation).** All tenants share the same ASR pool and Postgres. `tenant_id` column on every row, RLS in Postgres. Cheapest, hardest to debug noisy neighbors.
2. **Silo (container per tenant).** Each tenant gets their own ASR container, separate DB schema. Easier isolation, much higher infra cost. Sensible for regulated BPOs.
3. **Bridge (pooled compute, siloed data).** ASR/TTS pool shared, Postgres schema per tenant. The pragmatic middle.

For Indian SME / BPO with data-residency concerns: **bridge** is the right default. For dev API: **pooled**. Pick based on §GTM-1.1 winner.

### PRODUCT-2.2 — Migrate SQLite → Postgres `[CC]`
SQLite was fine for one user. It is not fine for multi-tenant. Schema sketch:

```sql
CREATE TABLE tenants (
  id UUID PRIMARY KEY,
  slug TEXT UNIQUE NOT NULL,
  plan TEXT NOT NULL,           -- 'free' | 'starter' | 'growth' | 'custom'
  status TEXT NOT NULL,         -- 'active' | 'suspended'
  created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE users (
  id UUID PRIMARY KEY,
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  email CITEXT UNIQUE NOT NULL,
  role TEXT NOT NULL,           -- 'owner' | 'admin' | 'member'
  -- ... auth columns (hashed pw or SSO subject)
);

CREATE TABLE api_keys (
  id UUID PRIMARY KEY,
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  key_hash TEXT NOT NULL,
  key_prefix TEXT NOT NULL,     -- first 8 chars for display
  scopes TEXT[] NOT NULL,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  last_used_at TIMESTAMPTZ,
  revoked_at TIMESTAMPTZ
);

CREATE TABLE sessions (
  id UUID PRIMARY KEY,
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  api_key_id UUID REFERENCES api_keys(id),
  started_at TIMESTAMPTZ NOT NULL,
  ended_at TIMESTAMPTZ,
  audio_seconds NUMERIC,
  status TEXT NOT NULL          -- 'active' | 'completed' | 'failed'
);

CREATE TABLE transcripts (
  id UUID PRIMARY KEY,
  session_id UUID NOT NULL REFERENCES sessions(id),
  tenant_id UUID NOT NULL,      -- denormalized for RLS, indexed
  text TEXT NOT NULL,
  language TEXT,
  confidence NUMERIC,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE usage_events (
  id BIGSERIAL PRIMARY KEY,
  tenant_id UUID NOT NULL,
  event_type TEXT NOT NULL,     -- 'asr_seconds' | 'llm_tokens' | 'tts_chars'
  quantity NUMERIC NOT NULL,
  occurred_at TIMESTAMPTZ DEFAULT NOW(),
  session_id UUID
);
CREATE INDEX ON usage_events (tenant_id, occurred_at);
```

Migration strategy: write a one-shot Python script that walks the SQLite blob format from `gemini_brain.py`, parses messages, writes to Postgres. Run once, archive the SQLite file, never touch again. Do not write a generic "ORM that supports both" — you will regret it.

### PRODUCT-2.3 — Auth and user management `[CC]`
- Use a managed auth provider for v1: **Clerk**, **WorkOS**, or **Supabase Auth**. Do not roll your own. Pick by SSO needs: BPOs will want SAML — WorkOS is the right call. Dev API audience: Clerk is faster.
- JWT contains `tenant_id` and `role`. Every request carries the JWT; FastAPI dependency extracts and pins it to request context.
- API keys (for programmatic access) belong to a tenant, not a user. Separate auth path from JWT.

### PRODUCT-2.4 — Billing `[OPS][CC]`
Three options:

- **Stripe + Stripe Metering** (formerly M3ter-lite). Native usage-based billing, supports per-minute / per-call / per-seat. Good for global. ~3% + fees.
- **Razorpay** for INR. Indian customers prefer INR invoices with GST. If your ICP is Indian, you need this.
- **Both:** Stripe for global, Razorpay for India.

Architecture:
- `usage_events` table (§2.2) is the source of truth.
- A nightly job aggregates per-tenant usage and pushes to Stripe Meters / Razorpay.
- Invoices generated monthly. Free tier has a hard cutoff at quota (don't be Twilio — be predictable).

### PRODUCT-2.5 — Async job pipeline `[CC]`
The current architecture is fully synchronous (WebSocket holds the connection through ASR + LLM + TTS). This breaks at scale.

Move to:
- **Sync path** (preserved): WebSocket for live conversations. Required for latency.
- **Async path** (new): file upload → queue → ASR worker → transcript stored → webhook to tenant. Use for "transcribe this 2-hour call recording." Pattern: client uploads to pre-signed S3 URL, Lambda/worker picks up, writes back.

Tech: use `pg-boss` if you're already on Postgres (you noted familiarity from your day job at NerveBase — same primitive). One less moving part than Celery/RQ.

### PRODUCT-2.6 — GPU autoscaling `[OPS]`
Hardest infra piece. GPUs are expensive and slow to spin up.

Pattern:
- **Warm pool:** keep N GPUs always on (N = expected p50 concurrent sessions).
- **Burst pool:** spot GPUs that come up on queue depth signal. Acceptance: 30-60s spin-up time, callers tolerate it for async, not sync.
- **Sync sessions** that can't get a warm slot: reject with 503 + Retry-After, or queue with explicit "waiting for capacity" UX. Don't let one user starve another.

Implementations: KEDA on Kubernetes is the textbook answer but heavy. RunPod Serverless handles cold-start in 5-15s for some configs — easier to ship. AWS ECS with capacity providers works too.

`[YOU]` Decide GPU strategy by month 4 based on actual usage patterns from Phase 1.

### HARDEN-2.1 — Tenant isolation tests `[CC]`
Write integration tests that *try* to break isolation:
- Tenant A's JWT trying to read Tenant B's session → 403
- Tenant A's API key issuing a query that joins on `tenant_id` from another tenant → empty result
- Brute-force enumeration of session IDs → rate-limited and returns 404 not 403 (don't leak existence)

If you adopt RLS in Postgres, these tests are your safety net for the day someone forgets a `WHERE tenant_id = $1`.

### HARDEN-2.2 — Audit log `[CC]`
Append-only `audit_log` table: who did what when. Required for any enterprise sale. Include API key usage, JWT logins, settings changes, data exports. Same pattern you have on NerveBase's `document_audit_log` — copy it.

### GTM-2.1 — From 1 design partner to 5 paying customers `[YOU]`
This is the hardest part of the runbook because no one can write it for you. Notes:

- Charge from day 1. "Free pilot" sets expectations you cannot reverse. ₹1 paid is infinitely more validating than ₹0 free.
- Case study after customer 1: write it down, with their permission. One real customer testimonial closes the next three.
- Inbound vs outbound: at this stage, outbound wins. SEO and content take 6-12 months to pay off. LinkedIn/email outreach pays off in 2 weeks.
- Hiring: don't hire a salesperson until you've personally closed 5 customers. Founders sell first. The patterns you learn become the playbook.

### GTM-2.2 — Pricing iteration `[YOU]`
By month 4, you should have:
- 5 paying customers
- Real numbers on: ACV, time-to-close, gross margin per customer, churn signals
- A second pricing experiment based on what objections you actually heard

Revise. The price you guessed in Phase 1 was wrong by at least 30% — usually too low.

---

**Phase 2 exit criteria:**
- `[ ]` 5 paying customers (any combination of segments), > ₹50k MRR
- `[ ]` Self-serve signup → first transcription < 10 minutes
- `[ ]` Tenant isolation tested and proven
- `[ ]` Billing automated end-to-end, you don't manually invoice
- `[ ]` Postgres migrated, SQLite gone from the codebase

---

## Phase 3 — Scale (Months 5+)

Goal: the system doesn't need you to be awake. Optional, depending on §0 ambitions.

Brief signposts only — by the time you're here, this runbook is stale and you should write your own.

- **Reliability:** multi-AZ, runbooks, on-call rotation (or PagerDuty cheap tier), SLO/SLI definitions, error budget policy.
- **Performance:** profile and remove the slowest 3 things in the pipeline. Usually: VAD, model loading, TTS first-chunk latency.
- **Model improvements:** fine-tune Whisper on your own customer data (with consent — clause in the ToS). The flywheel is real, but only if you've earned the data.
- **Compliance:** SOC 2 Type 1 (~$15-25k, 3-6 months) becomes a sales blocker around customer 10-20.
- **Team:** first hire is usually the second engineer (DevOps/infra-leaning) before a salesperson, unless you're a stronger engineer than seller.

---

## Appendix A — File-by-file Claude Code task list

Hand this section to Claude Code directly. Each task is scoped to be doable in one session.

### Sprint 1 (Phase 0)
1. `chore(repo): consolidate venvs into single pyproject.toml with [asr]/[tts]/[agent] extras` — touches `pyproject.toml`, `requirements*.txt` (delete), `README.md`.
2. `feat(infra): make download-model target, fetch whisper-hinglish-ct2 from release artifact` — touches `Makefile`, `scripts/fetch_model.py`, `.gitignore`.
3. `fix(tts): replace hardcoded Windows espeak path with shutil.which lookup` — `app/tts_server.py:10` and add cross-platform install docs.
4. `fix(test): commit or skip the missing sales_objection3.wav reference` — `app/test_local.py:41`.
5. `fix(infra): add port readiness check and SIGTERM trap to run.sh` — `run.sh`, `run.ps1`.
6. `fix(agent): guard playback_end_time deadlock when TTS returns None` — `run_agent.py` playback path.
7. `refactor(logging): replace print() with structlog JSON throughout app/` — touches every file with print(), adds `logging_config.py`.
8. `feat(db): bound SQLite growth, normalize messages table, add retention` — `app/db.py`, migration script.
9. `fix(audio): adaptive noise-floor thresholding, remove SILENCE_ENERGY magic constant` — `app/streaming/server.py`, `app/streaming/engine.py`.
10. `chore(repo): remove extensions and extensions-tts branches after confirming zero unique commits`.

### Sprint 2 (Phase 1)
11. `feat(auth): API key auth middleware with hashed storage and per-key rate limits`.
12. `feat(limits): input caps and timeouts on every endpoint`.
13. `feat(obs): Prometheus metrics + OpenTelemetry traces, instrument every pipeline stage`.
14. `feat(infra): Dockerfiles for asr/tts, docker-compose for local dev`.
15. `feat(benchmark): WER benchmark harness for your model + Sarvam + Deepgram + Whisper-large-v3`.

### Sprint 3 (Phase 2)
16. `feat(db): Postgres schema for tenants/users/api_keys/sessions/transcripts/usage_events with migrations`.
17. `feat(auth): integrate WorkOS (or Clerk) for tenant/user JWT auth`.
18. `feat(billing): Stripe Metering integration, daily usage aggregation job`.
19. `feat(jobs): async transcription via pg-boss for non-realtime workloads`.
20. `test(security): tenant isolation test suite, RLS verification`.

---

## Appendix B — Risks the runbook does not solve

Calling these out because they will bite you and they are not engineering problems:

1. **Whisper hallucinations on silence.** `faster-whisper` will sometimes invent text from background noise. Affects trust badly. Mitigation: VAD-gated frames + confidence threshold + post-hoc filter for known hallucination strings ("Thanks for watching!", subtitles-style artifacts). Not solvable, only manageable.
2. **Hinglish ground truth is hard.** Even human annotators disagree on whether to write a code-switched utterance in Devanagari, Roman, or mixed. Your WER numbers depend on annotation convention. Pick one and document it; otherwise benchmark wars become unwinnable.
3. **Indian regulatory drift.** DPDP Act (Digital Personal Data Protection) is in force as of 2025-26 rollouts. Voice data is personal data. Consent flows are mandatory. Talk to a lawyer before signing customer #1, not customer #10.
4. **The agent loop is a UX product, not a model product.** Latency, barge-in, conversation repair, error handling — these decide whether users hate the experience. Hiring a designer who has shipped voice products before is more valuable than another ML engineer for the next 12 months.
5. **You're solo (presumably).** This runbook is 3-4 months of work for a small team. As one person, multiply timelines by 1.5-2x and cut Phase 3 entirely.

---

## Appendix C — When to throw this runbook out

You should abandon this plan and write a new one if:
- Sarvam (or anyone) ships Hinglish ASR that beats yours by > 7 WER points on your benchmark *and* prices it below your infra cost. At that point: become a Sarvam customer and focus on the agent layer or vertical SaaS.
- One of your three GTM experiments returns 10x the others. Drop everything and go deep on the winner.
- A customer offers you ₹50 lakh+ for a custom on-prem deployment. Take it — but understand you've become a services business for 6 months. Decide if that's what you want.
- You hit Phase 2 month 3 with zero paying customers. Stop building, start selling. The product is fine. The motion isn't.

---

*Document version 1.0. Revisit at the end of each phase.*
