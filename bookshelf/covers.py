# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""Cover thumbnails and cover colours (mirrors the full setup's calibre_books.thumb / _colour / colours).

Each cover gets a small thumbnail for the shelves and its commonest colour (of five), with how light it is; the shelf
paints the book's spine and edges in that colour and picks light or dark lettering by the lightness. A book's spine is
drawn from that colour and its title: no spine art is bundled. If you have a spine picture of your own for a book,
put it in the data folder's spines/ as <book id>.jpg (or .png) and the shelf uses it.

Needs Pillow (optional: `pip install Pillow`). Without it, the shelves show the full covers and give each book a cloth
colour of its own, picked from its key.
"""
import json
import os
import threading

THUMB_H = 360
_lock = threading.Lock()

try:
    from PIL import Image
except ImportError:   # optional
    Image = None


def available():
    return Image is not None


class Covers:
    def __init__(self, data_dir):
        self.dir = data_dir / "cache" / "thumbs"
        self.file = data_dir / "cache" / "colours.json"
        self.spines = data_dir / "spines"
        self._data = None
        self._running = False

    def colours(self):
        if self._data is None:
            try:
                self._data = json.loads(self.file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._data = {}
        return self._data

    def _save(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.colours(), separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, self.file)

    def thumb(self, bid, src):
        """The thumbnail for a cover file (made on first ask), or None without Pillow."""
        if not Image or not src or not src.is_file():
            return None
        out = self.dir / ("%d.jpg" % int(bid))
        c = self.colours().get(str(bid))
        if out.is_file() and c and c.get("t") == int(src.stat().st_mtime):
            return out
        with _lock:
            if self.make(bid, src, out):
                self._save()
        return out if out.is_file() else None

    def make(self, bid, src, out):
        try:
            with Image.open(src) as im:
                im.draft("RGB", (THUMB_H * 2, THUMB_H * 2))
                im = im.convert("RGB")
                aspect = im.width / max(1, im.height)
                im.thumbnail((int(THUMB_H * 1.6), THUMB_H), Image.LANCZOS)
                out.parent.mkdir(parents=True, exist_ok=True)
                tmp = out.with_name(out.stem + ".%d.tmp" % threading.get_ident())
                im.save(tmp, "JPEG", quality=80, optimize=True)
                os.replace(tmp, out)
                c, lum = colour(im)
        except Exception:
            return False
        self.colours()[str(bid)] = {"c": c, "l": lum, "a": round(aspect, 3), "t": int(src.stat().st_mtime)}
        return True

    def warm(self, items):
        """Make every missing thumbnail and colour: [(id, cover path)]. Runs in the background after a page load."""
        if not Image or self._running:
            return
        def run():
            self._running = True
            try:
                for n, (bid, src) in enumerate(items):
                    self.thumb(bid, src)
            finally:
                self._running = False
        threading.Thread(target=run, daemon=True).start()

    def spine(self, bid):
        for ext in ("jpg", "png"):
            p = self.spines / ("%d.%s" % (int(bid), ext))
            if p.is_file():
                return p
        return None


def colour(im):
    """The cover's commonest colour (of five), as #rrggbb, and its luminance 0..1."""
    small = im.copy()
    small.thumbnail((64, 64))
    q = small.quantize(5)
    pal = q.getpalette()
    idx = sorted(q.getcolors(), reverse=True)[0][1]
    r, g, b = pal[idx * 3: idx * 3 + 3]
    return "#%02x%02x%02x" % (r, g, b), round((0.2126 * r + 0.7152 * g + 0.0722 * b) / 255, 3)
