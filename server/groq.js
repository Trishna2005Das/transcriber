// server/groq.js - Groq Whisper client.
//
// temperature=0 is deliberate. Whisper hallucinates ("Thanks for
// watching!", "Please subscribe") more at higher temperatures and a
// 3-second-per-chunk demo sees plenty of silence between utterances.
//
// No `language` param - Hinglish is code-switching by definition;
// forcing 'hi' makes Whisper transliterate English, forcing 'en' makes
// it drop Hindi. Auto-detect is the right trade-off here.

const GROQ_URL = 'https://api.groq.com/openai/v1/audio/transcriptions';
const GROQ_MODEL = 'whisper-large-v3-turbo';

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
