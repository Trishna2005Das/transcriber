$ErrorActionPreference = "Stop"

# Resolve single venv (prefer .venv, fall back to legacy env/venv).
$VenvDir = $env:VENV_DIR
if (-not $VenvDir) {
    foreach ($candidate in @(".venv", "env", "venv")) {
        if (Test-Path $candidate) { $VenvDir = $candidate; break }
    }
}
if (-not $VenvDir -or -not (Test-Path $VenvDir)) {
    Write-Host "❌ No virtualenv found. Run 'make install' first." -ForegroundColor Red
    exit 1
}

$AsrPort = if ($env:ASR_PORT) { [int]$env:ASR_PORT } else { 8000 }
$TtsPort = if ($env:TTS_PORT) { [int]$env:TTS_PORT } else { 8001 }
$StartupTimeout = if ($env:STARTUP_TIMEOUT) { [int]$env:STARTUP_TIMEOUT } else { 60 }

function Wait-ForPort {
    param([int]$Port, [int]$TimeoutSeconds, [string]$Label)
    for ($i = 1; $i -le $TimeoutSeconds; $i++) {
        $tcp = New-Object System.Net.Sockets.TcpClient
        try {
            $tcp.Connect("127.0.0.1", $Port)
            $tcp.Close()
            Write-Host "✅ $Label is up (after ${i}s)" -ForegroundColor Green
            return $true
        } catch {
            Start-Sleep -Seconds 1
        }
    }
    Write-Host "❌ Timed out after ${TimeoutSeconds}s waiting for $Label" -ForegroundColor Red
    return $false
}

$asrProcess = $null
$ttsProcess = $null

try {
    $activate = Join-Path $VenvDir "Scripts\Activate.ps1"
    if (-not (Test-Path $activate)) {
        $activate = Join-Path $VenvDir "bin\Activate.ps1"
    }

    Write-Host "🚀 Starting ASR server on :$AsrPort…" -ForegroundColor Cyan
    $asrProcess = Start-Process powershell -ArgumentList "-NoExit -Command `"& { . '$activate'; python -m uvicorn app.streaming.server:app --host 0.0.0.0 --port $AsrPort }`"" -PassThru

    Write-Host "🚀 Starting TTS server on :$TtsPort…" -ForegroundColor Cyan
    $ttsProcess = Start-Process powershell -ArgumentList "-NoExit -Command `"& { . '$activate'; python -m uvicorn app.tts_server:app --host 0.0.0.0 --port $TtsPort }`"" -PassThru

    if (-not (Wait-ForPort -Port $AsrPort -TimeoutSeconds $StartupTimeout -Label "ASR :$AsrPort")) { exit 1 }
    if (-not (Wait-ForPort -Port $TtsPort -TimeoutSeconds $StartupTimeout -Label "TTS :$TtsPort")) { exit 1 }

    Write-Host "🎙️ Starting Voice AI Sales Agent…" -ForegroundColor Green
    . $activate
    python run_agent.py
}
finally {
    Write-Host "🛑 Shutting down servers…" -ForegroundColor Cyan
    foreach ($proc in @($asrProcess, $ttsProcess)) {
        if ($proc -and -not $proc.HasExited) {
            Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
        }
    }
}
