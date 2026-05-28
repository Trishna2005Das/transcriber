// server/audio.js - WAV encoder.
//
// Wraps a Float32Array of mono 16 kHz samples in a 44-byte PCM-16 WAV
// container. Groq accepts WAV/MP3/M4A/FLAC/OGG/WebM; WAV is the
// cheapest to produce server-side with zero deps.

export function encodeWav(float32Samples, sampleRate = 16000) {
  const int16 = new Int16Array(float32Samples.length);
  for (let i = 0; i < float32Samples.length; i++) {
    const s = Math.max(-1, Math.min(1, float32Samples[i]));
    int16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  const dataSize = int16.byteLength;
  const buf = new ArrayBuffer(44 + dataSize);
  const view = new DataView(buf);
  const writeStr = (offset, s) => {
    for (let i = 0; i < s.length; i++) view.setUint8(offset + i, s.charCodeAt(i));
  };
  writeStr(0, 'RIFF');
  view.setUint32(4, 36 + dataSize, true);
  writeStr(8, 'WAVE');
  writeStr(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);                    // PCM
  view.setUint16(22, 1, true);                    // mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);       // byte rate
  view.setUint16(32, 2, true);                    // block align
  view.setUint16(34, 16, true);                   // bits per sample
  writeStr(36, 'data');
  view.setUint32(40, dataSize, true);
  new Uint8Array(buf, 44).set(new Uint8Array(int16.buffer));
  return Buffer.from(buf);
}
