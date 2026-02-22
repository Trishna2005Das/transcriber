import asyncio
import queue
import json
import re
import sys
import os
import argparse
import numpy as np
import sounddevice as sd
import websockets

from app.db import init_db, create_session, get_session, update_session
from app.gemini_brain import generate_reply

# TTS Initialization (Load once)
from TTS.api import TTS
print("🔄 Loading TTS Model...")
tts = TTS(model_name="tts_models/en/vctk/vits", progress_bar=False, gpu=False)
tts_sample_rate = tts.synthesizer.output_sample_rate

# Configuration
SAMPLE_RATE = 16000
CHUNK_DURATION_MS = 100
CHUNK_SIZE = int(SAMPLE_RATE * CHUNK_DURATION_MS / 1000)
SERVER_URI = "ws://localhost:8000/ws/live"
CHANNELS = 1
INTERRUPT_THRESHOLD = 0.05  # RMS threshold to trigger interruption

audio_queue: queue.Queue = queue.Queue()
tts_playing = False
interrupted = False

def audio_callback(indata, frames, time_info, status):
    global tts_playing, interrupted
    
    if status:
        pass # Ignore overflows for smooth UX

    chunk = indata[:, 0].copy()
    
    # Interruption logic
    if tts_playing:
        rms = np.sqrt(np.mean(chunk**2))
        if rms > INTERRUPT_THRESHOLD:
            # User is speaking out loud while TTS is playing!
            interrupted = True
            sd.stop() # Immediately halt the TTS playback
    else:
        # Only queue audio for ASR when TTS is NOT playing (or until interrupted)
        audio_queue.put(chunk)

async def run_agent():
    global tts_playing, interrupted
    
    print("=" * 60)
    print("🤖 Voice AI Sales Agent Initializing...")
    print("=" * 60)
    
    init_db()
    session_id = create_session()
    print(f"🗄️  Session created: {session_id}")

    try:
        async with websockets.connect(SERVER_URI, ping_interval=20, ping_timeout=30) as ws:
            print("✅ Connected to ASR backend. Start speaking!")
            print("   Press Ctrl+C to stop.\n")

            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype="float32",
                blocksize=CHUNK_SIZE,
                callback=audio_callback,
            )
            stream.start()

            full_transcript = ""
            last_unstable = ""
            prev_display_lines = 0
            
            # Initial Greeting
            history = get_session(session_id)
            greeting = "Hi there! Are you looking to upgrade your automated workflows today?"
            history.append({"role": "assistant", "content": greeting})
            update_session(session_id, history)
            
            print(f"\n👽 Agent: {greeting}")
            tts_playing = True
            interrupted = False
            wav = tts.tts(greeting)
            sd.play(np.array(wav), samplerate=tts_sample_rate)
            sd.wait()
            tts_playing = False
            
            # Drain queue to avoid processing voice that was queued during TTS if loopback happened
            while not audio_queue.empty():
                try: audio_queue.get_nowait()
                except queue.Empty: break

            try:
                while True:
                    # Get mic audio
                    try:
                        chunk = audio_queue.get(timeout=0.2)
                    except queue.Empty:
                        continue
                        
                    # Stream to WebSockets
                    await ws.send(chunk.astype(np.float32).tobytes())
                    
                    # Receive Transcription
                    msg = await ws.recv()
                    data = json.loads(msg)
                    
                    committed = data.get("committed", "")
                    last_unstable = data.get("unstable", "")
                    
                    # Live display logic
                    display = (full_transcript + " " + committed).strip()
                    if last_unstable: display += f"  \033[90m[{last_unstable}]\033[0m"
                    
                    if prev_display_lines > 0:
                        sys.stdout.write(f"\033[{prev_display_lines}A")
                        for _ in range(prev_display_lines):
                            sys.stdout.write("\033[2K\n")
                        sys.stdout.write(f"\033[{prev_display_lines}A")
                        
                    term_width = os.get_terminal_size().columns if sys.stdout.isatty() else 80
                    visible_len = len(display.replace("\033[90m", "").replace("\033[0m", ""))
                    prev_display_lines = max(1, (visible_len + term_width - 1) // term_width)
                    if display: print(f"🗣️  You: {display}", flush=True)
                    
                    if committed:
                        full_transcript = (full_transcript + " " + committed).strip()
                    
                    # When buffer_seconds goes to 0 or we get a clean slate, 
                    # it means ASR detected sustained silence and locked in the utterance.
                    if data.get("buffer_seconds", 0) < 0.5 and full_transcript:
                        user_text = full_transcript.strip()
                        if not user_text: continue
                            
                        # Complete sentence captured
                        print("\n🤔 Agent is thinking...")
                        
                        history = get_session(session_id)
                        history.append({"role": "user", "content": user_text})
                        update_session(session_id, history)
                        
                        # Get AI Response
                        reply = generate_reply(history)
                        history.append({"role": "assistant", "content": reply})
                        update_session(session_id, history)
                        
                        print(f"👽 Agent: {reply}")
                        
                        # Generate TTS
                        wav = tts.tts(reply)
                        
                        # Play TTS and monitor for interruption
                        tts_playing = True
                        interrupted = False
                        sd.play(np.array(wav), samplerate=tts_sample_rate)
                        
                        # Wait for playback to finish OR get interrupted
                        while sd.get_stream().active and not interrupted:
                            await asyncio.sleep(0.1)
                            
                        if interrupted:
                            print("\n🛑 Agent interrupted by user!")
                            
                        tts_playing = False
                        
                        # Clean up state for the next turn
                        full_transcript = ""
                        prev_display_lines = 0
                        
                        # Drain the mic queue so leftover acoustic echo isn't processed
                        while not audio_queue.empty():
                            try: audio_queue.get_nowait()
                            except queue.Empty: break

            except KeyboardInterrupt:
                print("\n⏹️  Stopping...")
            finally:
                stream.stop()
                stream.close()

    except ConnectionRefusedError:
        print("\n❌ Could not connect to ASR server. Ensure `uvicorn app.streaming.server:app` is running.")

if __name__ == "__main__":
    try:
        asyncio.run(run_agent())
    except KeyboardInterrupt:
        pass
