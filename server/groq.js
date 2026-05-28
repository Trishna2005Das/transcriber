// server/groq.js - Groq Whisper client.
//
// Two deliberate parameter choices below, both fight Hinglish-specific
// failure modes the demo hit in production:
//
// 1. `language: 'hi'` - force Hindi. Without it Whisper auto-detects per
//    3-second segment and on accented English / noisy audio guesses
//    Icelandic / Spanish / French (`Hæ, Marana se vuelve En Amerikó`
//    nonsense). Whisper's Hindi model was trained on heavily code-
//    switched Indian audio and handles embedded English words fine -
//    they come out in Latin, the Hindi words come out in Devanagari,
//    server/romanizer.js then turns the Devanagari into Latin too.
//
// 2. `prompt` - a short Hinglish-context sample. Whisper uses the prompt
//    as a style/register hint (NOT a vocabulary list - stuffing it with
//    keywords does not work). One natural sentence is enough to bias the
//    decoder toward Hinglish over pure Hindi or pure English.
//
// And `temperature=0` because Whisper hallucinates on silence ("Thanks
// for watching!", "Please subscribe") more at higher temperatures.
//
// Model is `whisper-large-v3` (not `-turbo`). Turbo is distilled and
// optimised for English + speed; on Hindi the full v3 is meaningfully
// more accurate. On Groq the latency hit is small (~+100-200 ms per
// segment) and worth it; on the free tier it does not change cost.

const GROQ_URL = 'https://api.groq.com/openai/v1/audio/transcriptions';
const GROQ_MODEL = 'whisper-large-v3';

// Whisper uses the prompt as a *style and register sample* (NOT a
// vocabulary list - stuffing it with keywords does not help). We give
// it a few sentences that span the registers a recruiter is likely to
// speak in: casual chat, work, and a self-introduction. Whisper biases
// the decoder toward this register which cuts the "wrong-language"
// drift on noisy chunks. Kept under the 224-token limit.
const HINGLISH_PROMPT = [
  'Yeh ek Hinglish conversation hai - Hindi aur English dono mix hote hain.',
  'Hello, my name is Trishna and main ek software engineer hoon.',
  'Aaj ka plan kya hai? Mujhe ek meeting attend karni hai aur phir lunch ke baad coffee.',
  'Project ka deadline kal hai, par main thoda busy hoon abhi.',
  'Kya tum mere saath ghoomne chaloge? Mujhe padhai karne mein bhi maza aata hai.',
  'Kaise ho? Sab theek hai? Chalo baat karte hain.',
].join(' ');

export async function transcribeWav(wavBuffer) {
  const apiKey = process.env.GROQ_API_KEY;
  if (!apiKey) {
    const err = new Error('GROQ_API_KEY not set on the server');
    err.status = 500;
    throw err;
  }

  const fd = new FormData();
  fd.append(
    'file',
    new Blob([wavBuffer], { type: 'audio/wav' }),
    'audio.wav',
  );
  fd.append('model', GROQ_MODEL);
  fd.append('language', 'hi');
  fd.append('prompt', HINGLISH_PROMPT);
  fd.append('response_format', 'json');
  fd.append('temperature', '0');

  const res = await fetch(GROQ_URL, {
    method: 'POST',
    headers: { Authorization: `Bearer ${apiKey}` },
    body: fd,
  });
  if (!res.ok) {
    const body = await res.text();
    const err = new Error(`groq ${res.status}: ${body.slice(0, 200)}`);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

// Exported for the /api/health endpoint so the deployed service can
// honestly report which model it is running.
export const GROQ_MODEL_NAME = GROQ_MODEL;
