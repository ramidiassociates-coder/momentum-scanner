# Weekend Market Masala (Aasha Anna video)

Makes the weekly talking-mascot video in English, Telugu-English and Hindi-English. Everything runs on a normal
computer for free: Anna is drawn in code (`charlib.py`), the voice is Kokoro TTS, and his mouth follows the voice.

1. Edit `episode.py` (the week's numbers, scenes and English lines) and `lines_i18n.py` (Telugu and Hindi lines).
2. Download the voice model once (`kokoro-v1.0.int8.onnx`, `voices-v1.0.bin` from the kokoro-onnx GitHub
   releases) and `pip install kokoro-onnx soundfile scipy pillow numpy`; Playwright + Chromium draw the cards.
3. Run, from this folder:
   ```
   python sprites.py classic          # Anna's faces and poses
   python panels.py                   # on-screen cards
   python audio.py en; python audio.py te; python audio.py hi
   python render_video.py classic build/anna_weekly_en.mp4
   BUILD=build_te python render_video.py classic build_te/anna_weekly_te.mp4
   BUILD=build_hi python render_video.py classic build_hi/anna_weekly_hi.mp4
   ```
4. Copy the 3 videos to `videos/anna/` and add the week to `videos/anna/episodes.json` (newest first).

Jokes poke fun at the market's mood only, never at companies or real people. "What could happen next week" is
framed as scenarios, never as buy or sell calls.
