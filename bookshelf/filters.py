# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""Which books a view shows, and in what shelves. The same rules as matches() and draw() in static/books3d.js (the
page filters as you type; this is the server's copy, used by /api/books and the search page, and by the tests).

Views: shelf (every kind the Settings allow), list (the same, as rows), search, series, audio (audiobooks only),
fics (fan fiction only). Every view takes the same options:
  q              words that must all appear in title, authors, series, tags, fandoms, relationships, characters
  hide_sequels   hide books in a series that aren't #1
  hide_finished  hide books marked finished
  fandom, rating, status, relationship   fic filters (exact, case folded)
"""
from .catalogue import compact, norm

VIEWS = ("shelf", "list", "search", "series", "audio", "fics")


def _hay(b):
    f = b.get("fic") or {}
    return norm(" ".join([b["t"], " ".join(b["a"]), b["s"], " ".join(b["g"]), " ".join(f.get("fd", [])),
                          " ".join(f.get("rel", [])), b.get("chars", "")]))


def matches(b, opt):
    if opt.get("hide_finished") and b.get("fin"):
        return False
    if opt.get("hide_sequels") and b.get("s") and b.get("si") not in (None, "") and float(b["si"]) != 1:
        return False
    q = norm(opt.get("q") or "")
    if q:
        hay = _hay(b)
        if not all(w in hay for w in q.split()):
            return False
    f = b.get("fic")
    for key, field in (("fandom", "fd"), ("relationship", "rel")):
        want = norm(opt.get(key) or "")
        if want and not (f and any(norm(x) == want for x in f.get(field, []))):
            return False
    for key, field in (("rating", "rt"), ("status", "st")):
        want = norm(opt.get(key) or "")
        if want and not (f and norm(f.get(field, "")) == want):
            return False
    return True


def view(records, name, opt, shows="all"):
    """{"books": [...compact...], "finished": [...]} for shelf/list/search/audio/fics; {"series": [...]} for series."""
    books = [compact(r) for r in records]
    kinds = {"all": ("book", "fic", "audio"), "books": ("book",), "fics": ("fic",), "audio": ("audio",)}[shows if shows in ("all", "books", "fics", "audio") else "all"]
    if name == "audio":
        books = [b for b in books if b["kind"] == "audio"]
    elif name == "fics":
        books = [b for b in books if b["kind"] == "fic"]
    elif name in ("shelf", "list"):
        books = [b for b in books if b["kind"] in kinds]
    books = [b for b in books if matches(b, opt)]
    if name == "series":
        groups = {}
        for b in books:
            if b["s"]:
                groups.setdefault(b["s"], []).append(b)
        out = []
        for s in sorted(groups, key=norm):
            items = sorted(groups[s], key=lambda b: (b["si"] if b["si"] is not None else 1e9, norm(b["t"])))
            out.append({"name": s, "books": items})
        return {"series": out}
    books.sort(key=lambda b: (norm((b["a"] or [""])[0].split()[-1] if b["a"] and b["a"][0].split() else ""), b["d"] or "9999", norm(b["s"]), b["si"] or 0, norm(b["t"])))
    # the Finished reading shelf goes last, newest finished first
    fin = sorted((b for b in books if b["fin"]), key=lambda b: b["fin"], reverse=True)
    rest = [b for b in books if not b["fin"]]
    return {"books": rest, "finished": fin}
