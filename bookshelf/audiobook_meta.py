# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""Audiobook tags and covers, read with the standard library only.

  mp4_meta(path)  M4B / M4A: the iTunes-style atoms (©nam, ©ART, ©alb, ©day, ©gen, desc/ldes, ©wrt, covr) and the
                  length from mvhd
  id3_meta(path)  MP3: ID3v2.3/2.4 frames (TIT2, TPE1, TALB, TYER/TDRC, TCON, COMM, TPUB, APIC); the length is
                  estimated from the first frame's bit rate

Mirrors the dashboard's audiobook_meta.py (which also tidies "Title (Series, Book 1)" names: see tidy()).
"""
import re
import struct
from pathlib import Path

from .book_metadata import image_ext

BITRATES = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0]


def tidy(title):
    """(title, series, index) from "Title (Series, Book 1 of 3)" and the like."""
    m = re.search(r"\(([^()]*?)[,:]?\s*(?:book|#|vol\.?|volume)\s*(\d+(?:\.\d+)?)(?:\s+of\s+\d+)?\)\s*$", title or "", re.I)
    if m:
        return title[:m.start()].strip(), m.group(1).strip(" ,"), float(m.group(2))
    return title, "", None


# ---- MP4 / M4B ----
def _atoms(f, start, end):
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        hdr = f.read(8)
        if len(hdr) < 8:
            return
        size, typ = struct.unpack(">I4s", hdr)
        head = 8
        if size == 1:
            size = struct.unpack(">Q", f.read(8))[0]
            head = 16
        elif size == 0:
            size = end - pos
        if size < head:
            return
        yield typ, pos + head, pos + size
        pos += size


def mp4_meta(path):
    out = {}
    with open(path, "rb") as f:
        f.seek(0, 2)
        total = f.tell()

        def find(start, end, chain):
            for typ, a, b in _atoms(f, start, end):
                if typ == chain[0]:
                    if len(chain) == 1:
                        return a, b
                    skip = 4 if typ == b"meta" else 0
                    return find(a + skip, b, chain[1:])
            return None
        mv = find(0, total, [b"moov", b"mvhd"])
        if mv:
            f.seek(mv[0])
            v = f.read(1)[0]
            f.seek(mv[0] + (20 if v == 1 else 12))
            if v == 1:
                scale, dur = struct.unpack(">IQ", f.read(12))
            else:
                scale, dur = struct.unpack(">II", f.read(8))
            if scale:
                out["duration"] = dur / scale
        il = find(0, total, [b"moov", b"udta", b"meta", b"ilst"])
        if il:
            keys = {b"\xa9nam": "title", b"\xa9ART": "artist", b"aART": "album_artist", b"\xa9alb": "album",
                    b"\xa9day": "pubdate", b"\xa9gen": "genre", b"desc": "description", b"ldes": "description",
                    b"\xa9wrt": "composer", b"\xa9cmt": "comment", b"covr": "cover"}
            for typ, a, b in _atoms(f, il[0], il[1]):
                k = keys.get(typ)
                if not k:
                    continue
                for dt, da, db in _atoms(f, a, b):
                    if dt != b"data" or db - da > 20 * 1024 * 1024:
                        continue
                    f.seek(da + 8)
                    val = f.read(db - da - 8)
                    if k == "cover":
                        if image_ext(val):
                            out["_cover"] = (val, image_ext(val))
                    elif k not in out:
                        out[k] = val.decode("utf-8", "replace").strip()
                    break
    return _shape(out)


# ---- MP3 / ID3 ----
def _syncsafe(b):
    return (b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3]


def _id3_text(b):
    if not b:
        return ""
    enc, body = b[0], b[1:]
    codec = {0: "latin-1", 1: "utf-16", 2: "utf-16-be", 3: "utf-8"}.get(enc, "latin-1")
    return body.decode(codec, "replace").replace("\x00", " ").strip()


def id3_meta(path):
    out = {}
    size_all = Path(path).stat().st_size
    with open(path, "rb") as f:
        h = f.read(10)
        tag_end = 0
        if h[:3] == b"ID3" and h[3] in (3, 4):
            ver, tag_size = h[3], _syncsafe(h[6:10])
            tag_end = 10 + tag_size
            data = f.read(min(tag_size, 30 * 1024 * 1024))
            p = 0
            names = {"TIT2": "title", "TPE1": "artist", "TPE2": "album_artist", "TALB": "album", "TYER": "pubdate",
                     "TDRC": "pubdate", "TCON": "genre", "TPUB": "publisher", "TCOM": "composer", "TLAN": "language"}
            while p + 10 <= len(data):
                fid = data[p:p + 4].decode("latin-1")
                if not re.match(r"^[A-Z0-9]{4}$", fid):
                    break
                fsz = _syncsafe(data[p + 4:p + 8]) if ver == 4 else struct.unpack(">I", data[p + 4:p + 8])[0]
                body = data[p + 10:p + 10 + fsz]
                p += 10 + fsz
                if fid in names and names[fid] not in out:
                    out[names[fid]] = _id3_text(body)
                elif fid == "COMM" and "description" not in out and len(body) > 4:
                    enc, rest = body[0], body[4:]
                    sep = b"\x00\x00" if enc in (1, 2) else b"\x00"
                    i = rest.find(sep)
                    if enc in (1, 2) and i % 2:
                        i = rest.find(sep, i + 1)
                    out["description"] = _id3_text(bytes([enc]) + rest[i + len(sep):] if i >= 0 else bytes([enc]) + rest)
                elif fid == "APIC" and "_cover" not in out:
                    enc = body[0]
                    i = body.find(b"\x00", 1)          # mime type ends
                    j = i + 2                          # picture type byte, then the description
                    sep = b"\x00\x00" if enc in (1, 2) else b"\x00"
                    k = body.find(sep, j)
                    if enc in (1, 2):
                        while k >= 0 and (k - j) % 2:
                            k = body.find(sep, k + 1)
                    img = body[k + len(sep):] if k >= 0 else b""
                    if image_ext(img):
                        out["_cover"] = (img, image_ext(img))
        # the length, from the first MPEG frame's bit rate (exact for constant bit rate files)
        f.seek(tag_end)
        chunk = f.read(65536)
        for i in range(len(chunk) - 4):
            if chunk[i] == 0xFF and chunk[i + 1] & 0xE0 == 0xE0:
                br = BITRATES[chunk[i + 2] >> 4]
                if br:
                    out["duration"] = (size_all - tag_end) * 8 / (br * 1000)
                    break
    return _shape(out)


def _shape(t):
    """Tags to catalogue fields. Audiobooks often put the book in album and the author in artist."""
    out = {}
    title = t.get("album") or t.get("title") or ""
    title, series, idx = tidy(title)
    out["title"] = title
    if series:
        out["series"], out["series_index"] = series, idx
    who = t.get("album_artist") or t.get("artist") or t.get("composer") or ""
    out["authors"] = [x.strip() for x in re.split(r"[;/&,]| and ", who) if x.strip()]
    if t.get("artist") and t.get("album_artist") and t["artist"] != t["album_artist"]:
        out["narrator"] = t["artist"]
    out["pubdate"] = (t.get("pubdate") or "")[:10]
    out["tags"] = [g.strip() for g in re.split(r"[;,/]", t.get("genre") or "") if g.strip() and g.strip().lower() not in ("audiobook", "audiobooks")]
    out["description"] = t.get("description") or t.get("comment") or ""
    out["publisher"] = t.get("publisher") or ""
    out["language"] = t.get("language") or ""
    if "duration" in t:
        out["duration"] = t["duration"]
    if "_cover" in t:
        out["_cover"] = t["_cover"]
    return {k: v for k, v in out.items() if v not in ("", [], None)}


def read_audio(path):
    ext = Path(path).suffix.lower()
    try:
        if ext in (".m4b", ".m4a", ".mp4"):
            return mp4_meta(path)
        if ext == ".mp3":
            return id3_meta(path)
    except (struct.error, OSError, IndexError, ValueError):
        return {}
    return {}
