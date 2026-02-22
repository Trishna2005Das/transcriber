$ErrorActionPreference = "Stop"

if (-not (Test-Path "env") -or -not (Test-Path "env_tts")) {
    Write-Host "❌ Error: Virtual environments (env or env_tts) not found." -ForegroundColor Red
    Write-Host "💡 Please run '.\deploy.ps1' first to set up the project." -ForegroundColor Yellow
    exit 1
}

$asrProcess = $null
$ttsProcess = $null

try {
    Write-Host "🚀 Starting Transcriber ASR Server in a new window..." -ForegroundColor Cyan
    $asrProcess = Start-Process powershell -ArgumentList "-NoExit -Command `"& { .\env\Scripts\Activate.ps1; python -m uvicorn app.streaming.server:app --host 0.0.0.0 --port 8000 }`"" -PassThru

    Write-Host "🚀 Starting TTS Server in a new window..." -ForegroundColor Cyan
    $ttsProcess = Start-Process powershell -ArgumentList "-NoExit -Command `"& { .\env_tts\Scripts\Activate.ps1; python -m uvicorn app.tts_server:app --host 0.0.0.0 --port 8001 }`"" -PassThru

    Write-Host "⏳ Waiting for servers to initialize (10 seconds)..." -ForegroundColor Yellow
    Start-Sleep -Seconds 10
    
    Write-Host "🎙️ Starting Voice AI Sales Agent..." -ForegroundColor Green
    & .\env\Scripts\Activate.ps1
    python run_agent.py
}
finally {
    Write-Host "🛑 Shutting down servers..." -ForegroundColor Cyan
    if ($asrProcess) { Stop-Process -Id $asrProcess.Id -Force -ErrorAction SilentlyContinue }
    if ($ttsProcess) { Stop-Process -Id $ttsProcess.Id -Force -ErrorAction SilentlyContinue }
}
