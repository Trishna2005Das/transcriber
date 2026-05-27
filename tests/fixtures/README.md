# Test fixtures

Drop a short (≤ 5 s) 16 kHz mono WAV at `tests/fixtures/sample.wav` to enable
the ASR pipeline smoke test in `tests/test_asr_pipeline.py`. The test will
auto-skip if no fixture exists.

Alternatively, point the test at any other file via env var:

```bash
WHISPER_HINGLISH_TEST_AUDIO=/path/to/audio.wav pytest tests/test_asr_pipeline.py
```

`*.wav` is gitignored repo-wide; either commit the specific fixture explicitly
with `git add -f tests/fixtures/sample.wav` (small files only) or generate it
on the runner.
