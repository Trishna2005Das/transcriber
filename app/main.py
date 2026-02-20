# app/main.py
from fastapi import FastAPI, WebSocket
from pydantic import BaseModel
from app.ws.stream import stream_handler
from app.tts_service import speak_text_realtime

app = FastAPI()

@app.websocket("/ws/transcribe")
async def ws_transcribe(ws: WebSocket):
    await stream_handler(ws)

class TextInput(BaseModel):
    text: str

@app.post("/speak")
def speak(input_data: TextInput):
    speak_text_realtime(input_data.text)
    return {"status": "Audio played successfully"}
