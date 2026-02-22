# Voice AI Sales Agent

The end-to-end voice sales AI agent is now complete! It integrates:
- **ASR**: Local Whisper streaming for instant transcription.
- **LLM**: Gemini 1.5 Flash for rapid, conversational, context-aware responses.
- **TTS**: Coqui TTS for locally generated speech.
- **Memory**: An SQLite database (`sessions.db`) to keep track of conversations.
- **Interruption**: Voice Activity Detection (VAD) to interrupt the agent when you speak.

## How to Run

You need **two terminal windows**.

### Terminal 1: Start the ASR Server
First, make sure the Whisper streaming server is running. This handles the heavy lifting of converting your voice to text.

```bash
# Activate your virtual environment first if needed
source venv/bin/activate  # on Linux/Mac
# .\env\Scripts\Activate.ps1  # on Windows

# Run the server
uvicorn app.streaming.server:app --host 0.0.0.0 --port 8000
```
> Wait until you see `✅ Model loaded`.

### Terminal 2: Start the Voice Agent
Now, run the agent script. This script connects to the ASR server, talks to Gemini, and plays audio through your speakers.

```bash
# Activate your virtual environment first if needed
source venv/bin/activate  # on Linux/Mac
# .\env\Scripts\Activate.ps1  # on Windows

# Run the voice agent
python run_agent.py
```

## Tips for the Best Experience
1. **Use Headphones:** The interruption feature listens for loud noises. If it hears its *own* voice coming from your laptop speakers, it might interrupt itself! Using headphones prevents this "loopback".
2. **Speak Naturally:** The agent is designed to handle pauses and natural speech.
3. **Interrupt It:** Try speaking while the agent is talking to see it stop and listen to you immediately!
