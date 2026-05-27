import os
import time
from google import genai
from dotenv import load_dotenv

from app.logging_config import get_logger
from app.metrics import gemini_replies_total, gemini_reply_latency_ms

log = get_logger(__name__)

load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not GEMINI_API_KEY:
    raise ValueError("GEMINI_API_KEY not found in .env or environment variables.")

# Use the new stable SDK client
client = genai.Client(api_key=GEMINI_API_KEY)

# Use the stable production model
MODEL_NAME = os.environ.get("GEMINI_MODEL", "gemini-3-flash-preview")

SYSTEM_INSTRUCTION = (
    "You are a persuasive but natural conversational sales agent. "
    "Your goal is to sell 'Pen of 10$', a premium pen. "
    "You respond conversationally, like a human. "
    "Keep responses extremely short and engaging, usually 1 or 2 sentences max. "
    "Ask follow-up questions. "
    "Handle objections smartly."
)

def format_history_for_gemini(conversation_history: list):
    """
    Format our simple [{"role": "user", "content": "..."}] 
    into the new Google GenAI SDK's Content format
    """
    gemini_history = []
    
    # The new SDK uses 'user' and 'model' roles
    for msg in conversation_history:
        role = "user" if msg["role"] == "user" else "model"
        
        # New SDK Content structure: types.Content(role="user", parts=[types.Part.from_text(text="...")])
        # Or dictionary shorthand is still often supported:
        gemini_history.append({
            "role": role,
            "parts": [{"text": msg["content"]}]
        })
    return gemini_history

def generate_reply(conversation_history: list) -> str:
    """
    conversation_history format:
    [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello!..."}]

    We limit the context sent to Gemini to the last 10 messages (5 turns).
    """
    history_to_send = (
        conversation_history[-10:] if len(conversation_history) > 10 else conversation_history
    )
    gemini_formatted = format_history_for_gemini(history_to_send)

    if not gemini_formatted:
        log.info("gemini_empty_history_default_greeting")
        return "Hello! How can I help you today?"

    if gemini_formatted[-1]["role"] != "user":
        log.info("gemini_skipped_non_user_tail")
        return "I'm sorry, could you repeat that?"

    start = time.monotonic()
    try:
        response = client.models.generate_content(
            model=MODEL_NAME,
            contents=gemini_formatted,
            config=genai.types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION
            ),
        )
        text = response.text or ""
        latency_ms = int((time.monotonic() - start) * 1000)
        log.info(
            "gemini_reply_ok",
            model=MODEL_NAME,
            history_len=len(gemini_formatted),
            reply_len=len(text),
            latency_ms=latency_ms,
        )
        gemini_replies_total.labels(model=MODEL_NAME, status="ok").inc()
        gemini_reply_latency_ms.labels(model=MODEL_NAME, status="ok").observe(latency_ms)
        return text
    except Exception as e:
        latency_ms = int((time.monotonic() - start) * 1000)
        log.exception(
            "gemini_api_error",
            error=str(e),
            error_type=type(e).__name__,
            model=MODEL_NAME,
            latency_ms=latency_ms,
        )
        gemini_replies_total.labels(model=MODEL_NAME, status="error").inc()
        gemini_reply_latency_ms.labels(model=MODEL_NAME, status="error").observe(latency_ms)
        return "Sorry, I'm having a little trouble connecting right now."
