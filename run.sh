chmod +x run.sh#!/bin/bash

# Activate the virtual environment
if [ -d "venv" ]; then
    source venv/bin/activate
elif [ -d "env" ]; then
    source env/bin/activate
else
    echo "❌ Error: Virtual environment (venv or env) not found."
    echo "💡 Please run './deploy.sh' first to set up the project."
    exit 1
fi

echo "🚀 Starting Transcriber ASR Server in background..."
uvicorn app.streaming.server:app --host 0.0.0.0 --port 8000 &
SERVER_PID=$!

echo "⏳ Waiting for server to initialize..."
sleep 5

echo "🎙️ Starting Voice AI Sales Agent..."
python run_agent.py

echo "🛑 Shutting down server..."
kill $SERVER_PID
