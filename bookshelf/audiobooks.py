# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""The audiobook player's place: which part, how far in, and when the book was finished.

The player (static/player.js) saves {part, t} every few seconds and on pause; reaching the end of the last part marks
the book finished (and the book page can unmark it). Mirrors the dashboard's audiobooks.place_set / state, which keep
the same {part, t, fraction, done} per book.
"""


def clean_place(rec, data):
    parts = len(rec.get("files") or [])
    try:
        part = max(0, min(parts - 1, int(data.get("part", 0))))
        t = max(0.0, float(data.get("t", 0)))
    except (TypeError, ValueError):
        raise ValueError("Bad place")
    out = {"part": part, "t": round(t, 1)}
    try:
        out["fraction"] = max(0.0, min(1.0, float(data.get("fraction", 0))))
    except (TypeError, ValueError):
        pass
    return out, bool(data.get("ended")) and part == parts - 1


def save_place(cat, bid, data):
    """Save the place; the end of the last part marks the book finished. Returns (place, record)."""
    rec = cat.get(bid)
    if not rec or rec.get("kind") != "audio":
        raise KeyError(bid)
    place, ended = clean_place(rec, data)
    if ended:
        place["done"] = True
        if not rec.get("finished_at"):
            rec = cat.set_finished(bid, True)
    cat.set_place(bid, place)
    return place, rec
