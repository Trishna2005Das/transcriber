// server/romanizer.js
//
// Converts Devanagari runs in a transcript to Hunterian romanisation,
// leaving English words, numbers, and punctuation untouched.
//
// Whisper with `language=hi` returns Hindi words in Devanagari and
// English words in Latin already. We only transliterate the Devanagari
// runs. Hunterian "casual" mode (sanskritMode = false) gives the kind
// of romanisation an Indian reader expects ("maza", "kya", "hai") -
// not the academic IAST/IAST diacritics ("mažā", "kyā", "ḥai") that
// look wrong in chat.

import { transliterate } from '@indic-tools/hindi-transliterate';

// Devanagari Unicode block (plus the danda punctuation that sits there).
const DEVANAGARI_RANGE = /[ऀ-ॿ]/;
const DEVANAGARI_GLOBAL = /[ऀ-ॿ]/g;

// The combining nukta (U+093C) modifies the previous consonant (e.g. ढ + ़
// = ढ़ retroflex). The library does not transliterate it and leaks it
// through as a literal character in the middle of the romanised word
// ("paḍha़aaii"). Casual Hinglish romanisation conventionally drops the
// retroflex distinction (पढ़ाई is written "padhai", गाड़ी "gaadi") so
// stripping the nukta before transliteration produces the expected output.
const NUKTA = /़/g;

/**
 * Romanise a mixed Hinglish string.
 *
 * Splits on whitespace, transliterates only tokens that contain a
 * Devanagari char, passes everything else through unchanged. Token-level
 * rather than whole-string so a stray English word inside a Hindi
 * sentence is never mangled by the romaniser, and conversely so a
 * stray Devanagari char in an otherwise-English phrase still gets
 * romanised.
 *
 * @param {string} text - mixed Devanagari + Latin transcript from Whisper
 * @returns {string} same shape, Devanagari rewritten in Roman
 */
export function romanizeHinglish(text) {
  if (!text) return text;
  // Fast path: no Devanagari at all -> pure English segment, return as-is.
  if (!DEVANAGARI_RANGE.test(text)) return text;

  // Preserve whitespace tokens (the `()` group in split) so the output
  // has the exact same spacing as the input.
  return text
    .split(/(\s+)/)
    .map((token) => {
      if (!DEVANAGARI_RANGE.test(token)) return token;
      try {
        // Pre-strip nukta so the lib does not leak it into the middle of
        // the romanised word. Post-strip any residual Devanagari as a
        // belt-and-braces guard against other combining marks the lib
        // does not handle.
        const cleaned = token.replace(NUKTA, '');
        const romanised = transliterate(cleaned, false); // sanskritMode=false -> casual Hunterian
        return romanised.replace(DEVANAGARI_GLOBAL, '');
      } catch {
        // Never drop a token because the romaniser errored - return
        // it with any Devanagari stripped so we at least do not show
        // raw script the user cannot read.
        return token.replace(DEVANAGARI_GLOBAL, '');
      }
    })
    .join('');
}
