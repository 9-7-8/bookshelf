# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""Read aloud in the reader (mirrors the full setup's book_voice.py).

POST /books/voice {text, voice, speed} -> one passage as MP3. The reader (static/booksread.js) sends the book a few
sentences at a time, a couple ahead of what's playing, so nothing is made before it's needed. The voices are Kokoro,
run on this computer by voice_worker.py, started on the first request and kept running. Where the voice paused is
saved per person (POST /books/place {aloud: true}) and shown on the book's card.

The voice is optional. Settings names the Python that has the voice packages and the folder with the model files;
until both are there, the reader shows "Voice not installed" and the rest works as before.
"""
import json
import struct
import subprocess
import threading
from collections import OrderedDict
from pathlib import Path

WORKER = Path(__file__).with_name("voice_worker.py")
VOICES = [   # (Kokoro id, name shown, accent); the first is the default
    ("af_heart", "Heart (US)", "en-us"), ("bf_emma", "Emma (UK)", "en-gb"), ("am_michael", "Michael (US)", "en-us"),
    ("bm_george", "George (UK)", "en-gb"), ("af_bella", "Bella (US)", "en-us"), ("bf_alice", "Alice (UK)", "en-gb"),
    ("bm_fable", "Fable (UK)", "en-gb"), ("af_nicole", "Nicole (US, soft)", "en-us"), ("am_fenrir", "Fenrir (US)", "en-us")]
LANG = {v: l for v, _, l in VOICES}
MODEL_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")


class Voice:
    def __init__(self, settings):
        self.settings = settings
        self.lock = threading.Lock()
        self.proc = None
        self.cache = OrderedDict()   # the last few passages, so going back a sentence or two is instant

    def why_off(self):
        """"" when the voice can run, else why not (shown in the reader)."""
        py, models = self.settings["voice_python"], self.settings["voice_models"]
        if not py or not models:
            return "Read aloud isn't installed. See the README's \"Read aloud\" section, then set it up in Settings."
        if not Path(py).is_file():
            return "The voice's Python wasn't found (Settings)."
        if not all((Path(models) / f).is_file() for f in MODEL_FILES):
            return "The voice model files aren't in the folder named in Settings."
        return ""

    def voices(self):
        return [] if self.why_off() else [{"id": v, "name": n} for v, n, _ in VOICES]

    def _worker(self):
        if self.proc is None or self.proc.poll() is not None:
            self.proc = subprocess.Popen([self.settings["voice_python"], "-u", str(WORKER), self.settings["voice_models"]],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return self.proc

    def speak(self, text, voice, speed=1.0):
        why = self.why_off()
        if why:
            raise RuntimeError(why)
        text = " ".join(str(text).split())[:1500]
        voice = voice if voice in LANG else VOICES[0][0]
        speed = round(max(0.6, min(1.8, float(speed or 1))), 2)
        key = (text, voice, speed)
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key]
            data = b""
            for attempt in (1, 2):
                p = self._worker()
                try:
                    p.stdin.write((json.dumps({"text": text, "voice": voice, "speed": speed, "lang": LANG[voice]}) + "\n").encode())
                    p.stdin.flush()
                    n = struct.unpack(">I", p.stdout.read(4))[0]
                    data = p.stdout.read(n) if n else b""
                    break
                except (OSError, struct.error):
                    p.kill()
                    if attempt == 2:
                        raise
            if data:
                self.cache[key] = data
                while len(self.cache) > 40:
                    self.cache.popitem(last=False)
            return data
