# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""The read-aloud voice engine (mirrors the full setup's book_voice_worker.py). bookshelf/voice.py starts it with the
Python you name in Settings, the one where you installed the optional voice packages; the model folder is its first
argument. One request per stdin line, JSON {text, voice, speed, lang}; each answer on stdout is a 4-byte big-endian
length, then that many bytes of MP3 (length 0 = it failed). Kept running so the model loads once.

Optional install (see README, "Read aloud"): pip install kokoro-onnx soundfile numpy, and the two model files
kokoro-v1.0.onnx and voices-v1.0.bin in one folder. Nothing here downloads them, and none are bundled.
"""
import io
import os
import json
import re
import struct
import sys

import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro

M = sys.argv[1] if len(sys.argv) > 1 else "models"
k = Kokoro(os.path.join(M, "kokoro-v1.0.onnx"), os.path.join(M, "voices-v1.0.bin"))
out = sys.stdout.buffer


def commas(a, sr, text, speed):
    """Even out the voice's own pauses at commas (and colons, dashes) to 0.25 s, inside the clip, so the voice isn't
    restarted. Its pauses are found as the longest quiet stretches
    inside the piece, one per mark, and only stretches of 150 ms or more count (shorter ones are consonants)."""
    n = len(re.findall(r"[,:—–]|\s-\s", text))
    if not n:
        return a
    win = int(sr * 0.01)
    quiet = np.abs(a[:len(a) // win * win]).reshape(-1, win).max(axis=1) < 0.012
    runs, s = [], None
    for i, q in enumerate(quiet):
        if q and s is None:
            s = i
        elif not q and s is not None:
            if s > 0:
                runs.append((s, i - s))
            s = None
    runs = sorted([r for r in runs if r[1] >= 15], key=lambda r: -r[1])[:n]
    if len(runs) < n:
        return None   # the voice skipped a comma (it does after a short name: '"Mori, leave me'); see say()
    want = int(sr * 0.25 / speed)
    for s, ln in sorted(runs, key=lambda r: -r[0]):   # from the end, so earlier positions stay put
        a0, a1 = s * win, (s + ln) * win
        half = want // 2
        a = np.concatenate([a[:a0], a[a0:a0 + half] if a1 - a0 >= want else a[a0:a0 + (a1 - a0) // 2],
                            np.zeros(max(0, want - (a1 - a0)), dtype=a.dtype),
                            a[a1 - (want - half):a1] if a1 - a0 >= want else a[a0 + (a1 - a0) // 2:a1], a[a1:]])
    return a


def say(p, r):
    """One piece, its comma pauses 0.25 s. If the voice ran over a comma without stopping, the piece is voiced again in parts split at its commas, joined by 0.25 s."""
    speed = float(r.get("speed", 1))
    a, sr = k.create(p, voice=r["voice"], speed=speed, lang=r.get("lang", "en-us"))
    even = commas(a, sr, p, speed)
    if even is not None:
        return even, sr
    bits = [b for b in re.split(r"(?<=[,:\u2014\u2013])\s+", p) if b.strip()]
    out = []
    for i, b in enumerate(bits):
        x, sr = k.create(b, voice=r["voice"], speed=speed, lang=r.get("lang", "en-us"))
        out.append(trim(x, sr))
        if i < len(bits) - 1:
            out.append(np.zeros(int(sr * 0.25 / speed), dtype=x.dtype))
    return np.concatenate(out), sr


def trim(a, sr):
    """Cut the silence Kokoro leaves before and after a piece, keeping 25 ms so no sound is clipped; the pauses set below are then exactly what's heard."""
    loud = np.flatnonzero(np.abs(a) > 0.012)
    if not len(loud):
        return a[:0]
    pad = int(sr * 0.025)
    return a[max(0, loud[0] - pad):loud[-1] + pad]
for line in sys.stdin:
    try:
        r = json.loads(line)
        # a real breath at semicolons: each part voiced on its
        # own, a short silence between
        # and a longer one at an ellipsis (". . .", "...", "…")
        text = re.sub(r"\.\s*\.\s*\.", "…", r["text"])
        # only an ellipsis with a space after it is a pause: '"Mori…," Orin whispered' is read in one breath
        # commas aren't split: Kokoro's own comma pause
        # and the end of each sentence: 0.3 s, not after Mr. Mrs. Dr. and the like
        parts = []
        for p in re.split(r"(?<=[;…])\s+|(?<=…[\"'”’])\s+(?=[\"'“‘(]?[A-Z])|(?<=[.!?])\s+(?=[\"'“‘(]?[A-Z0-9])|(?<=[.!?][\"'”’)])\s+(?=[\"'“‘(]?[A-Z0-9])", text):
            if parts and re.search(r"\b(Mr|Mrs|Ms|Dr|St|Jr|Sr|Mt|vs)\.$", parts[-1]):
                parts[-1] += " " + p   # "Mr. Smith" stays together
            elif p.strip(" …"):
                parts.append(p)
        clips, sr = [], 24000
        for i, p in enumerate(parts):
            a, sr = say(p, r)
            clips.append(trim(a, sr))
            if i < len(parts) - 1:
                end = p.rstrip()[-1:]
                gap = 0.6 if end == "…" else 0.16 if end == ";" else 0.1   # end of a sentence: 0.1 s   # semicolon: 0.16 s
                clips.append(np.zeros(int(sr * gap / float(r.get("speed", 1))), dtype=a.dtype))
        audio = np.concatenate(clips)
        buf = io.BytesIO()
        sf.write(buf, audio, sr, format="MP3")
        data = buf.getvalue()
    except Exception as e:   # one bad sentence mustn't stop the reader
        print("voice failed: %r" % e, file=sys.stderr)
        data = b""
    out.write(struct.pack(">I", len(data)) + data)
    out.flush()
