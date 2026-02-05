# app/main.py
from fastapi import FastAPI, WebSocket
from app.ws.stream import stream_handler

app = FastAPI()

@app.websocket("/ws/transcribe")
async def ws_transcribe(ws: WebSocket):
    await stream_handler(ws)
