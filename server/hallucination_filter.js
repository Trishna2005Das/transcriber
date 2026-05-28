// server/hallucination_filter.js - drop the most common Whisper artefacts.
//
// Two failure modes covered here:
//
// 1. YouTube-style end-credits hallucination on silence ("Thanks for
//    watching!", "Please subscribe", "music"). `temperature=0` cuts the
//    rate but does not eliminate it. Full-string regex anchors so that
//    "thanks" or "subscribe" inside a real sentence still pass.
//
// 2. Wrong-language hallucination. Even with `language=hi` forced,
//    occasional accented-Latin or Icelandic / German / Nordic characters
//    leak through on very noisy audio (`Hæ, Marana se vuelve En Amerikó borð`
//    is the canonical broken example). After server-side romanisation a
//    legit Hinglish transcript is essentially ASCII Latin + spaces +
//    common punctuation - anything more than a 15 % "exotic" char ratio
//    is the model going off the rails and we drop the segment.
//
// IMPORTANT: this filter expects the ROMANISED text (Devanagari already
// converted to Latin by server/romanizer.js). Running it on raw
// Devanagari would trip the exotic-ratio guard on legit Hindi.

// The full-string blocklist.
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

// Characters that strongly signal Whisper picked a European language.
// Icelandic thorn / eth / ash, German eszett, ligatures. None of these
// appear in legit romanised Hinglish.
const HALLUCINATION_SCRIPT = /[þðæøßœÞÐÆØŒ]/;

// Fraction of non-ASCII, non-whitespace characters tolerated in romanised
// text. A correct Hinglish transcript after romanisation should be very
// close to 0 % - anything above this threshold is the model hallucinating
// in a different alphabet.
const EXOTIC_RATIO_LIMIT = 0.15;

function exoticRatio(text) {
  if (!text) return 0;
  // Anything outside ASCII printable + tab/newline/space counts as exotic.
  const exotic = (text.match(/[^\x00-\x7F]/g) || []).length;
  return exotic / text.length;
}

export function isHallucination(text) {
  const trimmed = (text || '').trim();
  if (!trimmed) return true;

  // YouTube end-credit family + the "you" / "music" / "bye" stubs.
  if (HALLUCINATION_PATTERNS.some((re) => re.test(trimmed))) return true;

  // European-language hallucination tells (Icelandic / Nordic / German).
  if (HALLUCINATION_SCRIPT.test(trimmed)) return true;

  // High exotic-char ratio after romanisation - the model drifted.
  if (exoticRatio(trimmed) > EXOTIC_RATIO_LIMIT) return true;

  return false;
}
