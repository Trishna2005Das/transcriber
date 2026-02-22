import os
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not GEMINI_API_KEY:
    raise ValueError("GEMINI_API_KEY not found in .env or environment variables.")

genai.configure(api_key=GEMINI_API_KEY)

# Using gemini-1.5-flash for lowest latency on streaming agent
model = genai.GenerativeModel(
    "gemini-1.5-flash",
    system_instruction=(
        "You are a persuasive but natural conversational sales agent. "
        "Your goal is to sell 'TranscribePro', a premium voice AI transcription service. "
        "You respond conversationally, not robotic. "
        "Keep responses extremely short and engaging, usually 1 or 2 sentences max. "
        "Ask follow-up questions. "
        "Handle objections smartly."
    )
)

def format_history_for_gemini(conversation_history: list):
    """
    Format our simple [{"role": "user", "content": "..."}] 
    into Gemini's {"role": "user", "parts": ["..."]} format
    """
    gemini_history = []
    for msg in conversation_history:
        role = "user" if msg["role"] == "user" else "model"
        gemini_history.append({
            "role": role,
            "parts": [msg["content"]]
        })
    return gemini_history

def generate_reply(conversation_history: list) -> str:
    """
    conversation_history format: 
    [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello!..."}]
    
    We limit the context sent to Gemini to the last 10 messages (5 turns).
    """
    history_to_send = conversation_history[-10:] if len(conversation_history) > 10 else conversation_history
    gemini_formatted = format_history_for_gemini(history_to_send)
    
    try:
        if not gemini_formatted:
            return "Hello! How can I help you today?"
            
        # Start a chat with the history up to the second-to-last message
        chat = model.start_chat(history=gemini_formatted[:-1])
        
        # Then send the latest user message
        if gemini_formatted[-1]["role"] == "user":
            user_msg = gemini_formatted[-1]["parts"][0]
            response = chat.send_message(user_msg)
            return response.text
        else:
            return "I'm sorry, could you repeat that?"
            
    except Exception as e:
        print(f"Gemini API Error: {e}")
        return "Sorry, I'm having a little trouble connecting right now."
