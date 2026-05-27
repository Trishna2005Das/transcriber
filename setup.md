# 🛠️ Setup Guide (legacy)

> ⚠️ **Deprecated.** The current install flow is `make install` against the single `pyproject.toml`. See the Quick Start in `README.md`. This file is kept for reference on the two-venv pre-pyproject workflow.

Complete step-by-step instructions to set up this project after cloning.

---

## Prerequisites

| Requirement | Details |
|---|---|
| **Python** | 3.10.x (project built with 3.10.11) |
| **GPU (recommended)** | NVIDIA GPU with CUDA 12.1 support |
| **OS** | Windows 10/11, Ubuntu 20.04+, or macOS |
| **Git** | For cloning the repository |

> ⚠️ **Python 3.10 is required.** Newer versions (3.12, 3.13, 3.14) may cause compatibility issues with PyTorch and other dependencies.

---

## Step 1: Clone the Repository

```bash
git clone <repo-url>
cd transcriber
```

---

## Step 2: Install Python 3.10

If you don't already have Python 3.10 installed, follow the instructions for your OS:

### Windows

1. Download **Python 3.10.11** from [python.org](https://www.python.org/downloads/release/python-31011/)
2. Run the installer
3. ✅ **Check "Add Python to PATH"** during installation
4. Verify:
   ```powershell
   py -3.10 --version
   # Expected: Python 3.10.11
   ```

### Linux (Ubuntu / Debian)

Python 3.10 may not be available in default repos on newer Ubuntu versions. Use the **deadsnakes PPA**:

```bash
sudo add-apt-repository ppa:deadsnakes/ppa
sudo apt update
sudo apt install python3.10 python3.10-venv python3.10-dev
```

Verify:
```bash
python3.10 --version
# Expected: Python 3.10.x
```

### macOS

```bash
brew install python@3.10
```

Verify:
```bash
python3.10 --version
# Expected: Python 3.10.x
```

---

## Step 3: Create & Activate Virtual Environment

### Windows (PowerShell)

```powershell
py -3.10 -m venv env
.\env\Scripts\Activate.ps1
```

> If `py -3.10` doesn't work and Python 3.10 is your only Python, you can use `python -m venv env` instead.

### Linux / macOS

```bash
python3.10 -m venv env
source env/bin/activate
```

### Verify the virtual environment is active

```bash
python --version
# Should show: Python 3.10.x
```

You should see `(env)` at the beginning of your terminal prompt.

---

## Step 4: Install PyTorch (CUDA 12.1)

Install PyTorch **before** the other dependencies. This project requires the CUDA 12.1 build for GPU acceleration:

```bash
pip install torch==2.5.1+cu121 torchaudio==2.5.1+cu121 torchvision==0.20.1+cu121 --index-url https://download.pytorch.org/whl/cu121
```

> 💡 **No NVIDIA GPU?** Use the CPU-only version instead (transcription will be significantly slower):
> ```bash
> pip install torch==2.5.1 torchaudio==2.5.1 torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cpu
> ```

---

## Step 5: Install Dependencies

```bash
pip install -r requirements.txt
```

This installs all required packages including `faster-whisper`, `librosa`, `sounddevice`, `websockets`, `rapidfuzz`, etc.

---

## Step 6: Download Model Weights

The project uses a fine-tuned Whisper V3 model (CTranslate2 INT8 quantized). The model folder is **not included** in the repository (it's in `.gitignore`).

You need to obtain the `whisper-hinglish-ct2/` folder and place it in the **project root**:

```
transcriber/
├── whisper-hinglish-ct2/    ← Place the model folder here
│   ├── model.bin
│   ├── config.json
│   ├── tokenizer.json
│   ├── vocabulary.txt
│   └── ...
├── app/
├── requirements.txt
└── ...
```

> 📥 Ask the repository owner for the model weights (shared drive link, Hugging Face, etc.)

---

## Step 7: Run the Server

Start the streaming ASR server:

```bash
uvicorn app.streaming.server:app --host 0.0.0.0 --port 8000
```

You should see:
```
🔄 Loading fine-tuned Hinglish model...
✅ Model loaded
INFO:     Uvicorn running on http://0.0.0.0:8000
```

---

## Step 8: Connect Microphone Client (Optional)

In a **separate terminal** (with the virtual environment activated), run:

```bash
python mic_client.py
```

This captures live audio from your microphone and streams it to the server at `ws://localhost:8000/ws/live`.

- Speak into your microphone to see real-time Hinglish transcription
- Press `Ctrl+C` to stop

---

## Quick Reference (TL;DR)

### Windows

```powershell
git clone <repo-url>
cd transcriber
py -3.10 -m venv env
.\env\Scripts\Activate.ps1
pip install torch==2.5.1+cu121 torchaudio==2.5.1+cu121 torchvision==0.20.1+cu121 --index-url https://download.pytorch.org/whl/cu121
pip install -r requirements.txt
# Place whisper-hinglish-ct2/ model folder in project root
uvicorn app.streaming.server:app --host 0.0.0.0 --port 8000
```

### Linux / macOS

```bash
git clone <repo-url>
cd transcriber
# Install Python 3.10 first (see Step 2 above)
python3.10 -m venv env
source env/bin/activate
pip install torch==2.5.1+cu121 torchaudio==2.5.1+cu121 torchvision==0.20.1+cu121 --index-url https://download.pytorch.org/whl/cu121
pip install -r requirements.txt
# Place whisper-hinglish-ct2/ model folder in project root
uvicorn app.streaming.server:app --host 0.0.0.0 --port 8000
```

---

## Troubleshooting

| Problem | Solution |
|---|---|
| `python3.10: command not found` (Linux) | Run `sudo add-apt-repository ppa:deadsnakes/ppa && sudo apt update && sudo apt install python3.10 python3.10-venv` |
| `py -3.10` not recognized (Windows) | Ensure Python 3.10 was installed with "Add to PATH" checked. Try reinstalling. |
| `CUDA not available` | Verify NVIDIA drivers are installed. Run `nvidia-smi` to check. |
| Model loading fails | Ensure `whisper-hinglish-ct2/` folder exists in the project root with all model files. |
| `sounddevice` / microphone errors | Install PortAudio: `sudo apt install portaudio19-dev` (Linux) or ensure mic permissions are granted. |
| `ModuleNotFoundError` | Make sure the virtual environment is activated (`(env)` should appear in your prompt). |
