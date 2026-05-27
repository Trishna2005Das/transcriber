# Grafana dashboards

Three dashboards, all built against the Prometheus metric names declared
in `app/metrics.py`. Drop them into any Grafana instance that scrapes
the ASR + TTS `/metrics` endpoints, or use the provisioning files here
to spin up a local Grafana via docker-compose.

| File | What it shows | Tags |
|---|---|---|
| `dashboards/transcriber-asr.json` | session open/close, transcription latency percentiles, hallucination + rate-limit counters, Gemini reply throughput, active sessions | `asr` |
| `dashboards/transcriber-tts.json` | synthesis throughput, latency percentiles, success rate, top API keys by volume | `tts` |
| `dashboards/transcriber-agent-turn.json` | the agent-turn latency budget from runbook §PRODUCT-1.1 — ASR + Gemini + TTS p95 stacked against the 1.5 s target | `agent`, `latency-budget` |

Metric coverage is verified by `tests/integration/test_observability.py`
— if you add a panel that references a metric, add the name to the
parametrised list there so removing it from the code breaks CI before
the dashboard goes blank.

## Local stack

The repo doesn't ship Prometheus + Grafana containers because the
runbook leaves the observability backend choice (Prometheus self-hosted
vs Grafana Cloud free vs Better Stack vs Axiom) as a §HARDEN-1.3 [OPS]
decision. To stand up a quick local view:

```bash
docker run -d --name prom -p 9090:9090 \
  -v "$PWD/grafana/prometheus.example.yml:/etc/prometheus/prometheus.yml" \
  prom/prometheus

docker run -d --name grafana -p 3000:3000 \
  -e PROMETHEUS_URL=http://host.docker.internal:9090 \
  -v "$PWD/grafana/provisioning:/etc/grafana/provisioning" \
  -v "$PWD/grafana/dashboards:/etc/grafana/provisioning/dashboards" \
  grafana/grafana
```

A reference `prometheus.example.yml` is not committed; create one with
two scrape targets (`asr:8000/metrics`, `tts:8001/metrics`) when you
need it.

## Alert rules

Out of scope for this commit. The runbook §HARDEN-1.3 lists the four
must-have alerts: GPU OOM, ASR p99 > 2 s, Gemini 5xx rate > 5 %,
disk > 80 %. Wire them as Grafana Alerting rules or PromQL rule files
when the observability backend is picked.
