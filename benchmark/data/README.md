# Benchmark annotation conventions

WER numbers are only as good as the ground-truth transcripts under them.
This document is the convention. **Read it before adding samples.** A
manifest that mixes conventions makes the WER scoreboard meaningless
and the comparison against Sarvam / Deepgram unwinnable.

---

## 1. Audio format

| Property | Required value |
|---|---|
| Container | `.wav` (PCM, no compression) |
| Sample rate | **16 000 Hz** |
| Channels | **1 (mono)** |
| Bit depth | 16-bit signed |
| Max duration | 180 s per sample (target 30 s – 120 s) |

Resample / downmix before commit:

```bash
ffmpeg -i input.m4a -ar 16000 -ac 1 -sample_fmt s16 -y benchmark/audio/<id>.wav
```

The CLI runner (`benchmark/run.py`) calls `validate_audio()` on every
sample by default; a mis-shaped file fails the run, not silently corrupts
the score.

## 2. Romanization

**Reference transcripts are written in Roman script.** No Devanagari, no
mixed scripts. This is the load-bearing convention — every backend's
output is normalised through the same lowercase + punctuation-stripping
pipeline (`jiwer.Compose`), so the side that emits Devanagari while the
other side emits Roman would score ~100 % WER for trivial cosmetic
reasons.

If a sample is mostly English, write it in lowercase English. If it's
Hinglish, romanize the Hindi portion using **ITRANS-lite**:

| Sound | Use | NOT |
|---|---|---|
| आ / aa | `aa` | `a`, `ā` |
| ई / ee | `ee` or `i` (whichever sounds closer) | `ī`, `ii` |
| ऊ / oo | `oo` or `u` | `ū`, `uu` |
| क | `k` (not `ka`) | |
| ख | `kh` | |
| ट / ठ | `t` / `th` | retroflex marker omitted |
| ड / ढ | `d` / `dh` | |
| च / छ | `ch` / `chh` | |
| श / ष | `sh` | |
| Schwa-final consonants | drop the implicit `a` (write `kar`, not `kara`) | |

Examples:
- "मैं आज ऑफिस नहीं जाऊंगा" → `main aaj office nahi jaunga`
- "कल मीटिंग के बाद कॉल करेंगे" → `kal meeting ke baad call karenge`

When in doubt, transcribe a single sample two ways and pick the one
closer to how the model already outputs it on a few sanity examples —
then commit to that choice across the whole manifest.

## 3. Lowercase + punctuation

- Lowercase everything. The scoring transform lowercases anyway, but
  consistency keeps human review sane.
- Strip terminal punctuation (`.`, `?`, `!`).
- Keep apostrophes only where they change meaning (`it's`, not
  `its`).
- Numbers spelled out (`two thousand twenty six`), not digits
  (`2026`), unless they're identifiers (`gst 12345`).
- No filler annotations (no `[laugh]`, `[uh]`, `[pause]`). Just the
  intended words.

## 4. Required fields

```json
{
  "id": "s001",
  "audio": "benchmark/audio/s001.wav",
  "reference": "main aaj office nahi jaunga",
  "noise_profile": "clean",
  "code_switch_density": "high"
}
```

| Field | Required | Notes |
|---|---|---|
| `id` | yes | `[A-Za-z0-9_.\-]+`, max 64 chars, globally unique |
| `audio` | yes | path **relative to repo root** |
| `reference` | yes | Roman, lowercase, see §2 |
| `noise_profile` | optional (default `clean`) | one of `clean`, `call-center`, `mobile-speakerphone`, `background-music`, `noisy-outdoor` |
| `code_switch_density` | optional (default `medium`) | `low` (<10 % code-switched), `medium` (10–40 %), `high` (>40 %) |
| `duration_s` | optional | float; the runner computes it if missing |
| `notes` | optional | free-form, ignored by scoring |

## 5. Coverage targets (per runbook GTM-1.2)

Aim for **50–100 samples** before publishing the first benchmark page,
spread roughly as:

| Noise profile | Code-switch low | medium | high |
|---|---:|---:|---:|
| clean | 4 | 8 | 8 |
| call-center | 4 | 8 | 8 |
| mobile-speakerphone | 4 | 6 | 6 |
| background-music | 0 | 2 | 2 |
| noisy-outdoor | 0 | 2 | 2 |

Imbalance is acceptable for v0; document it.

## 6. Consent + licensing

Every sample must come from one of:

1. Audio you produced or own outright;
2. A speaker who has given **written consent** for use in this benchmark
   (template at `docs/runbooks/consent-template.md` once we draft it);
3. A public domain / CC0 dataset (cite in `notes`).

**No samples from production customer calls** unless the customer has
signed a data-use clause for benchmarking. The runbook flags DPDP Act
exposure (Appendix B §3) — voice data is personal data; benchmark
samples are governed by the same rules as production audio.

## 7. The manifest is gitignored

`benchmark/audio/` and `benchmark/manifest.jsonl` are listed in
`.gitignore` so audio binaries don't end up in repo history. Distribute
the dataset out-of-band (HuggingFace dataset, signed-URL S3, an internal
NAS). `benchmark/data/manifest.example.jsonl` is the schema reference
and IS committed.
