#!/usr/bin/env python3
"""Download the whisper-hinglish-ct2 model weights.

The model is not committed to git (too large). This script fetches it from
one of three sources, in priority order:

1. `WHISPER_MODEL_HF_REPO` env var → snapshot-download from Hugging Face Hub.
   Example: `export WHISPER_MODEL_HF_REPO=trishnadas7897/whisper-hinglish-ct2`

2. `WHISPER_MODEL_URL` env var → download a tarball or zip from any HTTPS URL.
   Supported: `.tar.gz`, `.tgz`, `.tar`, `.zip`.

3. If neither env var is set, this script prints instructions and exits 1.

The destination directory is `./whisper-hinglish-ct2/` at the repo root (or
`WHISPER_MODEL_DIR` if set). If the directory already contains the expected
files, the script is a no-op.

Run from repo root:

    python scripts/fetch_model.py
    # or
    make download-model
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL_DIR = REPO_ROOT / "whisper-hinglish-ct2"
EXPECTED_FILES = ("model.bin", "config.json", "tokenizer.json")


def model_is_present(model_dir: Path) -> bool:
    if not model_dir.is_dir():
        return False
    missing = [f for f in EXPECTED_FILES if not (model_dir / f).exists()]
    if missing:
        print(f"[fetch_model] {model_dir} exists but is missing: {missing}")
        return False
    return True


def fetch_from_hf(repo_id: str, model_dir: Path) -> None:
    try:
        from huggingface_hub import snapshot_download
    except ImportError as e:
        sys.exit(
            f"[fetch_model] huggingface_hub not installed ({e}). "
            "Run `make install` first, or `pip install huggingface_hub`."
        )
    print(f"[fetch_model] downloading from Hugging Face: {repo_id}")
    revision = os.environ.get("WHISPER_MODEL_HF_REVISION", "main")
    snapshot_download(
        repo_id=repo_id,
        revision=revision,
        local_dir=str(model_dir),
        local_dir_use_symlinks=False,
    )
    print(f"[fetch_model] downloaded into {model_dir}")


def fetch_from_url(url: str, model_dir: Path) -> None:
    print(f"[fetch_model] downloading archive from {url}")
    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        archive_path = Path(tmp.name)
    try:
        with urllib.request.urlopen(url) as resp, open(archive_path, "wb") as out:
            sha = hashlib.sha256()
            while chunk := resp.read(1 << 20):
                out.write(chunk)
                sha.update(chunk)
        print(f"[fetch_model] sha256: {sha.hexdigest()}")
        expected = os.environ.get("WHISPER_MODEL_SHA256")
        if expected and expected.lower() != sha.hexdigest().lower():
            sys.exit(
                f"[fetch_model] checksum mismatch! "
                f"expected={expected} got={sha.hexdigest()}"
            )

        model_dir.mkdir(parents=True, exist_ok=True)
        if url.endswith((".tar.gz", ".tgz", ".tar")):
            mode = "r:gz" if url.endswith((".tar.gz", ".tgz")) else "r:"
            with tarfile.open(archive_path, mode) as tf:
                tf.extractall(path=model_dir)
        elif url.endswith(".zip"):
            with zipfile.ZipFile(archive_path) as zf:
                zf.extractall(path=model_dir)
        else:
            sys.exit(f"[fetch_model] unsupported archive format for url: {url}")
        print(f"[fetch_model] extracted into {model_dir}")
    finally:
        archive_path.unlink(missing_ok=True)


def main() -> int:
    model_dir = Path(os.environ.get("WHISPER_MODEL_DIR", DEFAULT_MODEL_DIR)).resolve()

    if model_is_present(model_dir):
        print(f"[fetch_model] model already present at {model_dir}; skipping")
        return 0

    hf_repo = os.environ.get("WHISPER_MODEL_HF_REPO")
    url = os.environ.get("WHISPER_MODEL_URL")

    if hf_repo:
        fetch_from_hf(hf_repo, model_dir)
    elif url:
        fetch_from_url(url, model_dir)
    else:
        sys.stderr.write(
            "[fetch_model] no source configured.\n\n"
            "Set one of:\n"
            "  WHISPER_MODEL_HF_REPO=<user>/<repo>\n"
            "  WHISPER_MODEL_URL=https://.../whisper-hinglish-ct2.tar.gz\n\n"
            "Optional: WHISPER_MODEL_DIR (defaults to ./whisper-hinglish-ct2),\n"
            "         WHISPER_MODEL_SHA256 (verify URL downloads),\n"
            "         WHISPER_MODEL_HF_REVISION (defaults to 'main').\n"
        )
        return 1

    if not model_is_present(model_dir):
        sys.stderr.write(
            f"[fetch_model] download finished but {model_dir} still missing "
            f"expected files {EXPECTED_FILES}. Check the archive layout.\n"
        )
        return 1

    print(f"[fetch_model] ✓ model ready at {model_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
