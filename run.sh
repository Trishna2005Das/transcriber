#!/bin/bash

# Activate the virtual environment
if [ ! -d "venv" ] && [ ! -d "env" ] || [ ! -d "env_tts" ]; then
    echo "❌ Error: Virtual environments (env or env_tts) not found."
    echo "💡 Please run './deploy.sh' first to set up the project."
    exit 1
fi

echo "🚀 Starting Transcriber ASR Server in background..."
source ./venv/bin/activate || source ./venv/Scripts/activate || source ./env/bin/activate || source ./env/Scripts/activate
python -m uvicorn app.streaming.server:app --host 0.0.0.0 --port 8000 &
SERVER_PID=$!

echo "🚀 Starting TTS Server in background..."
source ./env_tts/bin/activate || source ./env_tts/Scripts/activate
python -m uvicorn app.tts_server:app --host 0.0.0.0 --port 8001 &
TTS_PID=$!

echo "⏳ Waiting for servers to initialize..."
sleep 5

echo "🎙️ Starting Voice AI Sales Agent..."
source ./venv/bin/activate || source ./venv/Scripts/activate || source ./env/bin/activate || source ./env/Scripts/activate
python run_agent.py

echo "🛑 Shutting down servers..."
kill $SERVER_PID
kill $TTS_PID
