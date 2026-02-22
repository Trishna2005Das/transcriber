$ErrorActionPreference = "Stop"

Write-Host "🚀 Starting Deployment Setup for Transcriber..." -ForegroundColor Green

# 1. Check for Python
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host "❌ Error: Python could not be found. Please install Python 3.10 and try again." -ForegroundColor Red
    exit 1
}

# 2. Main Environment (env)
if (-not (Test-Path "env")) {
    Write-Host "📦 Creating a new Python virtual environment in 'env'..." -ForegroundColor Cyan
    python -m venv env
} else {
    Write-Host "✅ Virtual environment 'env' already exists." -ForegroundColor Green
}

Write-Host "🔄 Activating main virtual environment..." -ForegroundColor Cyan
& .\env\Scripts\Activate.ps1

Write-Host "⬆️ Upgrading pip..." -ForegroundColor Cyan
python -m pip install --upgrade pip

Write-Host "📥 Installing dependencies from requirements.txt..." -ForegroundColor Cyan
pip install torch==2.5.1+cu121 torchaudio==2.5.1+cu121 torchvision==0.20.1+cu121 --index-url https://download.pytorch.org/whl/cu121
if (Test-Path "requirements.txt") {
    pip install -r requirements.txt --extra-index-url https://download.pytorch.org/whl/cu121
} else {
    Write-Host "⚠️ Warning: requirements.txt not found!" -ForegroundColor Yellow
}

# 3. TTS Environment (env_tts)
if (-not (Test-Path "env_tts")) {
    Write-Host "📦 Creating a new Python virtual environment in 'env_tts'..." -ForegroundColor Cyan
    python -m venv env_tts
} else {
    Write-Host "✅ Virtual environment 'env_tts' already exists." -ForegroundColor Green
}

Write-Host "🔄 Activating TTS virtual environment..." -ForegroundColor Cyan
& .\env_tts\Scripts\Activate.ps1

Write-Host "⬆️ Upgrading pip in env_tts..." -ForegroundColor Cyan
python -m pip install --upgrade pip

Write-Host "📥 Installing dependencies from requirements_tts.txt..." -ForegroundColor Cyan
if (Test-Path "requirements_tts.txt") {
    pip install -r requirements_tts.txt
} else {
    Write-Host "⚠️ Warning: requirements_tts.txt not found!" -ForegroundColor Yellow
}

Write-Host "🌟 Setup complete! You can now start the Voice AI using .\run.ps1" -ForegroundColor Green
