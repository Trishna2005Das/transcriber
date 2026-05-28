// server/hallucination_filter.js - drop the most common Whisper artefacts.
//
// `temperature=0` already minimises these, but silent or near-silent
// segments occasionally still produce one of these strings. The list is
// deliberately conservative - full-string anchors, case-insensitive.
// Letting "thanks" or "subscribe" through inside a real sentence is
// better than swallowing a real word.

const HALLUCINATION_PATTERNS = [
  /^thanks?\s+for\s+watching[.!]?$/i,
  /^thank\s+you\s+for\s+watching[.!]?$/i,
  /^thanks?\s+for\s+watching\b.*\bsubscribe/i,
  /^please\s+subscribe[.!]?$/i,
  /^(don'?t\s+forget\s+to\s+)?(like|subscribe)(\s+and\s+(like|subscribe))?[.!]?$/i,
  /^see\s+you\s+(in\s+the\s+)?next\s+video[.!]?$/i,
  /^bye[.!]?$/i,
  /^[♪♫♬]+$/,                  // music notes
  /^\[?music\]?$/i,
  /^you$/i,
];

export function isHallucination(text) {
  const trimmed = (text || '').trim();
  if (!trimmed) return true;
  return HALLUCINATION_PATTERNS.some((re) => re.test(trimmed));
}
