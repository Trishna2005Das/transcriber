$ErrorActionPreference = "Stop"

$VenvDir = if ($env:VENV_DIR) { $env:VENV_DIR } else { ".venv" }
$Python = if ($env:PYTHON) { $env:PYTHON } else { "python" }
$CudaVersion = if ($env:CUDA_VERSION) { $env:CUDA_VERSION } else { "cu121" }

Write-Host "🚀 Deploying Transcriber" -ForegroundColor Green

if (-not (Get-Command $Python -ErrorAction SilentlyContinue)) {
    Write-Host "❌ $Python not found on PATH" -ForegroundColor Red
    exit 1
}

if (-not (Test-Path $VenvDir)) {
    Write-Host "📦 Creating venv at $VenvDir" -ForegroundColor Cyan
    & $Python -m venv $VenvDir
} else {
    Write-Host "✅ Venv $VenvDir already exists" -ForegroundColor Green
}

$activate = Join-Path $VenvDir "Scripts\Activate.ps1"
if (-not (Test-Path $activate)) {
    $activate = Join-Path $VenvDir "bin\Activate.ps1"
}
. $activate

Write-Host "⬆️ Upgrading pip / wheel" -ForegroundColor Cyan
python -m pip install --upgrade pip wheel

Write-Host "📥 Installing project (editable) with [asr,tts,agent,dev] extras" -ForegroundColor Cyan
pip install -e ".[asr,tts,agent,dev]"

if ($CudaVersion -and $CudaVersion -ne "skip") {
    Write-Host "🎯 Installing torch wheel for $CudaVersion" -ForegroundColor Cyan
    pip install --force-reinstall --no-deps `
        "torch==2.5.1+$CudaVersion" "torchaudio==2.5.1+$CudaVersion" `
        --index-url "https://download.pytorch.org/whl/$CudaVersion"
}

if (-not (Test-Path "whisper-hinglish-ct2")) {
    Write-Host "🧠 Fetching Whisper model" -ForegroundColor Cyan
    try {
        python scripts/fetch_model.py
    } catch {
        Write-Host "⚠️ Model fetch failed — set WHISPER_MODEL_HF_REPO or WHISPER_MODEL_URL" -ForegroundColor Yellow
        Write-Host "   then re-run 'make download-model' before '.\run.ps1'." -ForegroundColor Yellow
    }
}

Write-Host "🌟 Setup complete. Start with '.\run.ps1'" -ForegroundColor Green
