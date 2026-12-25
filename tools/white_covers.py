"""Flag covers that are over 90% white, so broken covers (a blank page, a white placeholder, a failed download) can
be looked at. Flags only: nothing is changed or deleted. Some real covers are mostly white, so each one is
"look at this", not "wrong".

Reads the cover thumbnails the library has already made (DATA/cache/thumbs; open the Books page once so they
exist). A pixel counts as white when all three colours are 235 or more. Writes DATA/white-covers.json and prints a
list, worst first.

    python tools/white_covers.py [--data DIR] [--threshold 0.9]
"""
import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from bookshelf.catalogue import Catalogue  # noqa: E402

WHITE = 235


def white_share(path):
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((120, 180))
        px = list(im.getdata())
    return sum(1 for r, g, b in px if r >= WHITE and g >= WHITE and b >= WHITE) / len(px) if px else 0.0


def main():
    ap = argparse.ArgumentParser(description="Flag mostly-white (possibly broken) covers.")
    ap.add_argument("--data", default=os.environ.get("BOOKSHELF_DATA") or str(ROOT / "data"))
    ap.add_argument("--threshold", type=float, default=0.9)
    a = ap.parse_args()
    data = Path(a.data)
    thumbs = data / "cache" / "thumbs"
    if not (data / "catalogue.sqlite").is_file():
        sys.exit("No library found in %s (pass --data)." % data)
    cat = Catalogue(data / "catalogue.sqlite")
    hits = []
    for t in sorted(thumbs.glob("*.jpg")):
        try:
            w = white_share(t)
        except Exception:
            continue
        if w > a.threshold:
            rec = cat.get(int(t.stem)) if t.stem.isdigit() else None
            if rec:
                hits.append((w, rec))
    hits.sort(key=lambda x: -x[0])
    (data / "white-covers.json").write_text(json.dumps(
        {"date": date.today().isoformat(), "threshold": a.threshold,
         "ids": [{"id": r["id"], "white": round(w, 3)} for w, r in hits]}, indent=1), encoding="utf-8")
    print("%d covers over %d%% white:" % (len(hits), round(a.threshold * 100)))
    for w, r in hits:
        print("  %3d%%  %s, %s  (id %s)" % (round(w * 100), r.get("title"), ", ".join(r.get("authors") or []), r["id"]))


if __name__ == "__main__":
    main()
