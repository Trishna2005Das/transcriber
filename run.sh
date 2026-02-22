#!/bin/bash

# Activate the virtual environment
source ./venv/bin/activate || source ./venv/Scripts/activate || source ./env/bin/activate || source ./env/Scripts/activate || {
    echo "❌ Error: Virtual environment not found or could not be activated."
    echo "💡 Please run './deploy.sh' first to set up the project."
    exit 1
}

echo "🚀 Starting Transcriber ASR Server in background..."
python -m uvicorn app.streaming.server:app --host 0.0.0.0 --port 8000 &
SERVER_PID=$!

echo "⏳ Waiting for server to initialize..."
sleep 5

echo "🎙️ Starting Voice AI Sales Agent..."
python run_agent.py

echo "🛑 Shutting down server..."
kill $SERVER_PID
