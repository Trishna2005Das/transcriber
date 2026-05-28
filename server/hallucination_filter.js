// server/hallucination_filter.js - drop the most common Whisper artefacts.
//
// Three failure modes covered here:
//
// 1. YouTube-style end-credits hallucination on silence ("Thanks for
//    watching!", "Please subscribe to my channel", "music"). `temperature=0`
//    cuts the rate but does not eliminate it. Full-string regex anchors
//    so that "thanks" or "subscribe" inside a real sentence still pass.
//
// 2. Wrong-language hallucination. Even with `language=hi` forced,
//    occasional accented-Latin or Icelandic / German / Nordic characters
//    leak through on very noisy audio. After server-side romanisation a
//    legit Hinglish transcript is essentially ASCII Latin + spaces +
//    common punctuation - anything more than a 15 % "exotic" char ratio
//    is the model going off the rails and we drop the segment.
//
// 3. Pathological repetition on silence ("hii hii hii hii hii hii"). When
//    Whisper has no signal it sometimes locks into a one-syllable loop.
//    If five or more consecutive tokens are identical we treat the chunk
//    as garbage. Five (not three) so legit emphasis like "haan haan haan"
//    still passes.
//
// IMPORTANT: this filter expects the ROMANISED text (Devanagari already
// converted to Latin by server/romanizer.js). Running it on raw
// Devanagari would trip the exotic-ratio guard on legit Hindi.

// The full-string blocklist.
const HALLUCINATION_PATTERNS = [
  /^thanks?\s+for\s+watching[.!]?$/i,
  /^thank\s+you\s+for\s+watching[.!]?$/i,
  /^thanks?\s+for\s+watching\b.*\bsubscribe/i,
  // "Please subscribe.", "Please subscribe to my channel.",
  // "Please do subscribe to the channel!", "Subscribe to my channel.", etc.
  /^(please\s+)?(do\s+)?subscribe(\s+to\s+(my|the|our)\s+(channel|video|videos))?[.!]?$/i,
  /^subscribe\s+to\s+(my|the|our)\s+(channel|video|videos)[.!]?$/i,
  /^(don'?t\s+forget\s+to\s+)?(like|subscribe)(\s+and\s+(like|subscribe))?[.!]?$/i,
  /^see\s+you\s+(in\s+the\s+)?next\s+(video|time)[.!]?$/i,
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

// How many consecutive identical tokens before we call it a hallucination.
// Set to 5 so legitimate spoken emphasis ("haan haan haan", "abhi abhi
// abhi abhi") still passes - 5+ identical short tokens in a row is the
// silence-loop pattern Whisper falls into, not real speech.
const MAX_CONSECUTIVE_REPEAT = 5;

function exoticRatio(text) {
  if (!text) return 0;
  // Anything outside ASCII printable + tab/newline/space counts as exotic.
  const exotic = (text.match(/[^\x00-\x7F]/g) || []).length;
  return exotic / text.length;
}

function hasRepetitionLoop(text) {
  const tokens = text
    .toLowerCase()
    .replace(/[.,!?;:"']/g, '')
    .split(/\s+/)
    .filter(Boolean);
  if (tokens.length < MAX_CONSECUTIVE_REPEAT) return false;
  let run = 1;
  for (let i = 1; i < tokens.length; i++) {
    if (tokens[i] === tokens[i - 1]) {
      run++;
      if (run >= MAX_CONSECUTIVE_REPEAT) return true;
    } else {
      run = 1;
    }
  }
  return false;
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

  // 5+ consecutive identical tokens = silence-loop hallucination.
  if (hasRepetitionLoop(trimmed)) return true;

  return false;
}
