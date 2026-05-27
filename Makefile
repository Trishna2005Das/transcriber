# Transcriber Makefile - single venv, optional extras.
#
# Quick start:
#   make venv          # create .venv
#   make install       # install all extras
#   make download-model  # fetch whisper-hinglish-ct2 weights
#   make run           # start ASR + TTS + agent
#
# Lockfile workflow (pip-tools):
#   make lock          # regenerate requirements.lock from pyproject.toml
#   make sync          # install exactly what's in requirements.lock

PY ?= python3
VENV ?= .venv
PIP := $(VENV)/bin/pip
PYBIN := $(VENV)/bin/python

.PHONY: help venv install install-asr install-tts install-agent install-dev all \
        lock sync download-model run run-asr run-tts run-agent clean test lint fmt

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'

venv: ## create .venv if missing
	@test -d $(VENV) || $(PY) -m venv $(VENV)
	@$(PIP) install --upgrade pip wheel

install: venv ## install runtime + all three extras + dev tools (single venv)
	$(PIP) install -e ".[asr,tts,agent,dev]"

install-asr: venv ## install just the ASR extra
	$(PIP) install -e ".[asr]"

install-tts: venv ## install just the TTS extra
	$(PIP) install -e ".[tts]"

install-agent: venv ## install just the agent extra
	$(PIP) install -e ".[agent]"

install-dev: venv ## install dev tools only
	$(PIP) install -e ".[dev]"

lock: install-dev ## regenerate requirements.lock with hashes
	$(VENV)/bin/pip-compile --generate-hashes --strip-extras \
	  --extra asr --extra tts --extra agent \
	  --output-file requirements.lock pyproject.toml

sync: venv ## install exactly what's pinned in requirements.lock
	$(PIP) install --require-hashes -r requirements.lock

download-model: ## fetch whisper-hinglish-ct2 weights into ./whisper-hinglish-ct2/
	$(PYBIN) scripts/fetch_model.py

run: ## start ASR + TTS + agent (foreground)
	./run.sh

run-asr: ## start only the ASR WebSocket server
	$(VENV)/bin/uvicorn app.streaming.server:app --host 0.0.0.0 --port 8000

run-tts: ## start only the TTS HTTP server
	$(VENV)/bin/uvicorn app.tts_server:app --host 0.0.0.0 --port 8001

run-agent: ## start only the agent (requires ASR + TTS already running)
	$(PYBIN) run_agent.py

test: ## run pytest
	$(VENV)/bin/pytest -v

lint: ## ruff lint
	$(VENV)/bin/ruff check .

fmt: ## ruff format
	$(VENV)/bin/ruff format .

clean: ## remove caches and build artefacts
	rm -rf build dist *.egg-info .pytest_cache .mypy_cache .ruff_cache __pycache__
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
