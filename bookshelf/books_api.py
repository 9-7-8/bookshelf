# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""The shelves' routes, the same as the full setup's bookshelf.py (and book_edit.py, book_reports.py, book_voice.py,
library_people.py), so static/books3d.js and static/booksread.js are the same files on both sides (PARITY.md).

Pages:  /books/library (also /)  every book       /books/shelf   the Bookshelf: only the books you add, drag to order
        /books/audio (also /audio)  audiobooks     /books/read?id=   the reader (foliate-js; PDFs in the browser)
        /audio/listen?f=lib&n=<id>  the audiobook player, in the shelf's frame
Data:   GET /books/data  /books/shelfdata  /audio/data  /books/info?id=  /books/edit?k=  /books/descsearch?q=
        GET /books/cover?id=[&s=l]  /books/spineimg?f=<id>  /books/file?id=&fmt=
Writes: POST /books/shelf /books/mark /books/finished /books/edit /books/undo /books/coverset /books/lookup
        /books/settings /books/dupcheck /books/upload /books/import (the owner), /books/report /books/place
        /books/voice (anyone who may read; a report is resolved by the owner)

Keys: "c<id>" for a book, "a:lib:<id>" for an audiobook (the full setup's are "c<calibre id>" and
"a:<shelf>:<n>"). The shelf's short records use the same letters on both sides (catalogue.compact).
"""
import base64
import html
import json
import re
from pathlib import Path
from urllib.parse import unquote

from . import ao3, audiobooks, book_metadata, catalogue, pages
from .book_import import Refused, safe_join
from .library_state import KINDS, person_of

TEXT = "text/plain; charset=utf-8"
EDIT_FIELDS = list(catalogue.FIELDS)


# ---- keys and records ----
def key_of(rec):
    return ("a:lib:%d" if rec.get("kind") == "audio" else "c%d") % rec["id"]


def id_of(k):
    m = re.match(r"^(?:c|a:lib:)(\d+)$", str(k or ""))
    return int(m.group(1)) if m else None


def plain(s):
    """Text from a description that may hold HTML, made safe: tags dropped, escaped, paragraphs kept."""
    t = re.sub(r"(?i)<\s*(br|/p|/div|/li)\s*/?>", "\n", str(s or ""))
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    paras = [" ".join(p.split()) for p in re.split(r"\n\s*\n|\n", t)]
    return "".join("<p>%s</p>" % html.escape(p) for p in paras if p)


def short(app, rec):
    """What a shelf needs to draw one book (the full setup's calibre_books.compact / audiobook_shelf.listing)."""
    c = catalogue.compact(rec)
    c["k"] = key_of(rec)
    c.pop("cu", None)
    col = app.covers.colours().get(str(rec["id"]))
    if col:
        c.update(c=col["c"], l=col["l"], ar=col["a"])
    if app.covers.spine(rec["id"]):
        c["sp"] = str(rec["id"])
    if rec.get("kind") == "audio":
        c.update(id=None, af="lib", an=rec["id"], col=rec.get("collection") or "", desc=plain(rec.get("description")), nar=rec.get("narrator") or "")
        if rec.get("cover"):
            c["cu"] = "/books/cover?id=%d" % rec["id"]
    return c


def listing(app, audio):
    recs = [r for r in app.cat.all() if (r.get("kind") == "audio") == audio]
    app.covers.warm([(r["id"], _cover_path(app, r)) for r in recs if r.get("cover")])
    return [short(app, r) for r in recs]


def _cover_path(app, rec):
    s = app.settings
    try:
        if rec.get("cover"):
            return safe_join(s.library_dir, rec["cover"])
        if rec.get("cover_external") and s["calibre_library"]:
            root = Path(s["calibre_library"]).resolve()
            return safe_join(root, Path(rec["cover_external"]).resolve().relative_to(root))
    except (ValueError, Refused):
        return None
    return None


def info(app, rec, person):
    """One book with everything known (the full setup's calibre_books.info + /books/info)."""
    files = []
    for f in rec.get("files") or []:
        files.append({"fmt": (f.get("fmt") or "").upper(), "name": f.get("orig") or Path(f.get("path", "")).name,
                      "size": f.get("size") or 0})
    fic = {f: rec.get(f) for f in catalogue.FIC_FIELDS if rec.get(f)} or None
    return {"id": rec["id"], "title": rec.get("title", ""), "authors": rec.get("authors") or [],
            "comments": plain(rec.get("description")), "tags": rec.get("tags") or [], "pub": rec.get("publisher") or "",
            "ids": {"isbn": rec["isbn"]} if rec.get("isbn") else {}, "langs": [rec["language"]] if rec.get("language") else [],
            "files": files, "fic": fic, "reports": app.state.reports_for(rec["id"]),
            "reading": app.state.place(person, rec["id"], "read"), "voice": app.state.place(person, rec["id"], "voice")}


def editable(rec):
    out = {f: rec.get(f) for f in EDIT_FIELDS}
    for f, kind in catalogue.FIELDS.items():
        if out[f] is None and kind == "list":
            out[f] = []
        elif out[f] is None and kind in ("str", "text"):
            out[f] = ""
    return out


def _file_for(app, rec, fmt):
    files = rec.get("files") or []
    for n, f in enumerate(files):
        if (f.get("fmt") or "").upper() == (fmt or "").upper() or not fmt:
            return n
    return None


# ---- GET ----
def get(h, path, q):
    """True when this module answered."""
    app, s = h.app, h.app.settings
    owner = h.role == "owner"
    person = person_of(h.ident)[0]
    J = lambda st, d: h.json(st, d)
    if path in ("/", "/books", "/books/library"):
        h.send(200, pages.books_page(s, h.csrf(), "library", h.role))
        return True
    if path == "/books/shelf":
        h.send(200, pages.books_page(s, h.csrf(), "shelf", h.role))
        return True
    if path in ("/audio", "/books/audio"):
        h.send(200, pages.books_page(s, h.csrf(), "audio", h.role))
        return True
    if path == "/books/data":
        J(200, {"books": listing(app, False), "on": sorted(app.state.on_shelf()) if owner else [],
                "marked": app.state.marks() if owner else [], "reported": app.state.reported_ids(),
                "finished": {}})
        return True
    if path == "/audio/data":
        J(200, {"books": listing(app, True)})
        return True
    if path == "/books/shelfdata":
        if not owner:
            J(403, {})
            return True
        by = {key_of(r): short(app, r) for r in app.cat.all()}
        for b in by.values():
            b["own"] = True
        J(200, {"shelves": app.state.shelf(by), "marked": app.state.marks(), "finished": {}})
        return True
    if path == "/books/descsearch":
        words = [w for w in catalogue.norm(q.get("q", "")[:200]).split() if w]
        hits = []
        if words:
            for r in app.cat.all():
                d = catalogue.norm(re.sub(r"<[^>]+>", " ", r.get("description") or ""))
                if d and all(w in d for w in words):
                    hits.append(key_of(r))
        J(200, hits)
        return True
    if path == "/books/info":
        rec = app.cat.get(q.get("id", "")) if q.get("id", "").isdigit() else None
        J(200, info(app, rec, person)) if rec else J(404, {})
        return True
    if path == "/books/edit":
        if not owner:
            J(403, {})
            return True
        rec = app.cat.get(id_of(q.get("k")) or 0)
        if not rec:
            J(404, {})
            return True
        J(200, {"book": editable(rec), "history": _history(app, rec["id"]), "calibre": {"queued": 0, "waiting_for": "",
            "last_error": rec.get("calibre_error") or ""}, "settings": {"openlibrary_enabled": bool(s["openlibrary_enabled"]),
            "ao3_enabled": bool(s["ao3_enabled"])}, "pending": False})
        return True
    if path == "/books/cover":
        rec = app.cat.get(q.get("id", "")) if q.get("id", "").isdigit() else None
        p = _cover_path(app, rec) if rec else None
        if not p or not p.is_file() or not book_metadata.image_ext(p.read_bytes()[:16]):
            h.send(404, "No cover", TEXT)
            return True
        if q.get("s") != "l":
            p = app.covers.thumb(rec["id"], p) or p
        h.send_file(p, csp="default-src 'none'")
        return True
    if path == "/books/spineimg":
        p = app.covers.spine(q["f"]) if q.get("f", "").isdigit() else None
        h.send_file(p, csp="default-src 'none'") if p else h.send(404, "", TEXT)
        return True
    if path == "/books/file":
        rec = app.cat.get(q.get("id", "")) if q.get("id", "").isdigit() else None
        n = (int(q["n"]) if q.get("n", "").isdigit() else _file_for(app, rec, q.get("fmt"))) if rec else None
        if n is None or n >= len(rec.get("files") or []):
            h.send(404, "No such file", TEXT)
            return True
        from .bookshelf import serve_book_file
        serve_book_file(h, rec, n, inline=(q.get("fmt", "").upper() == "PDF" or q.get("inline") == "1"))
        return True
    if path == "/books/read":
        rec = app.cat.get(q.get("id", "")) if q.get("id", "").isdigit() else None
        if not rec or rec.get("kind") == "audio":
            h.send(404, "No such book", TEXT)
            return True
        fmts = [(f.get("fmt") or "").upper() for f in rec.get("files") or []]
        fmt = next((f for f in ("EPUB", "AZW3", "MOBI", "FB2", "CBZ", "PDF") if f in fmts), fmts[0] if fmts else "")
        data = {"id": rec["id"], "title": rec.get("title", ""), "authors": rec.get("authors") or [], "fmt": fmt,
                "place": app.state.place(person, rec["id"], "read"), "save": True,
                "voice": app.state.place(person, rec["id"], "voice"), "voices": app.voice.voices(),
                "voice_off": app.voice.why_off(), "csrf": h.csrf()}
        h.send(200, pages.read_page(s, data), csp=pages.READER_CSP)
        return True
    if path == "/audio/listen":
        rec = app.cat.get(q.get("n", "")) if q.get("n", "").isdigit() else None
        if not rec or rec.get("kind") != "audio":
            h.send(404, "No such audiobook", TEXT)
            return True
        place = audiobooks.place_for(app.cat, rec["id"], app.state, person)
        h.send(200, pages.listen_page(s, h.csrf(), rec, place, h.role, framed=True))
        return True
    return False


def _history(app, bid):
    out = []
    for e in app.cat.history(bid):
        out.append({"at": e.get("at"), "after": e.get("after") or {}, "before": e.get("before") or {}, "undone": bool(e.get("undone"))})
    return out


# ---- POST ----
OWNER_ONLY = {"/books/shelf", "/books/mark", "/books/finished", "/books/edit", "/books/undo", "/books/coverset",
              "/books/lookup", "/books/settings", "/books/dupcheck", "/books/upload", "/books/import"}


def post(h, path, q):
    app, s = h.app, h.app.settings
    if not (path in OWNER_ONLY or path in ("/books/report", "/books/place", "/books/voice", "/audio/place")):
        return False
    if path in OWNER_ONLY and h.role != "owner":
        h.send(403, "Only the library's owner can do that.", TEXT)
        return True
    person = person_of(h.ident)
    if path == "/books/upload":   # one file, the raw body, its name in X-Filename (the shelf's Add books)
        n = int(h.headers.get("Content-Length") or 0)
        name = unquote(h.headers.get("X-Filename") or "")
        try:
            staged = app.importer.receive(h.rfile, n, name, "")
            rec = app.importer.ingest(staged, Path(name.replace("\\", "/")).name)
        except Refused as e:
            if e.status == 413:
                h.close_connection = True
            h.send(409 if e.dup else e.status, str(e), TEXT)
            return True
        h.json(200, {"ok": True, "name": rec.get("title")})
        return True
    try:
        data = h.body_json()
    except ValueError as e:
        h.send(400, str(e), TEXT)
        return True
    try:
        out = _post(h, app, s, path, data, person)
        if isinstance(out, _Raw):
            h.send(200, bytes(out), out.ctype, csp="default-src 'none'")
        else:
            h.json(200, out)
    except PermissionError as e:
        h.send(403, str(e), TEXT)
    except KeyError:
        h.send(404, "No such book", TEXT)
    except (ValueError, TypeError, Refused) as e:
        h.send(400, str(e), TEXT)
    except RuntimeError as e:
        h.send(503, str(e), TEXT)
    return True


def _rec(app, k):
    rec = app.cat.get(id_of(k) or 0)
    if not rec:
        raise KeyError(k)
    return rec


def _post(h, app, s, path, data, person):
    cat, st = app.cat, app.state
    if path == "/books/shelf":
        return st.shelf_set(data)
    if path == "/books/mark":
        return st.mark_set(data.get("id"), bool(data.get("on")))
    if path == "/books/finished":
        rec = _rec(app, data.get("k"))
        date = data.get("date") if re.match(r"^\d{4}-\d{2}-\d{2}$", str(data.get("date") or "")) else None
        rec = cat.set_finished(rec["id"], bool(data.get("on")), date)
        return {"ok": True, "k": key_of(rec), "finished": rec.get("finished_at") or ""}
    if path == "/books/report":
        if data.get("resolve") is not None:
            if h.role != "owner":
                raise PermissionError("Only the owner resolves reports")
            return st.report_resolve(data.get("id"), data["resolve"])
        return st.report_add(person, data.get("id"), data.get("text"), data.get("kind"))
    if path == "/books/place":
        if not str(data.get("id", "")).isdigit():
            raise ValueError("Which book?")
        return st.place_set(person[0], data["id"], "voice" if data.get("aloud") else "read", data)
    if path == "/audio/place":   # the audiobook player: this person's place; the end marks it finished (the owner's)
        place, rec = audiobooks.save_place(cat, int(data.get("id")), data, st, person[0])
        return {"place": place, "finished": rec.get("finished_at") or ""}
    if path == "/books/voice":
        if not str(data.get("text", "")).strip():
            raise ValueError("Nothing to read")
        clip = app.voice.speak(data["text"], data.get("voice"), data.get("speed", 1))
        if not clip:
            raise RuntimeError("Couldn't voice that passage")
        return _Raw(clip, "audio/mpeg")
    if path == "/books/settings":
        s.update({k: bool(data[k]) for k in ("openlibrary_enabled", "ao3_enabled") if k in data})
        return {"openlibrary_enabled": bool(s["openlibrary_enabled"]), "ao3_enabled": bool(s["ao3_enabled"])}
    if path == "/books/dupcheck":
        out = {}
        for name in (data.get("names") or [])[:2000]:
            b, why = cat.find_dup(file_name=Path(str(name)).name)
            out[str(name)] = ("%s (%s)" % (b.get("title"), why)) if b else ""
        return out
    if path == "/books/import":
        return {"ok": True}   # uploads are added as they arrive
    rec = _rec(app, data.get("k"))
    bid = rec["id"]
    if path == "/books/edit":
        fields = {f: v for f, v in (data.get("fields") or {}).items() if f in catalogue.FIELDS}
        rec, changed = cat.edit(bid, fields, bool(data.get("only_empty")))
        _calibre_push(app, rec, changed)
        return {"book": editable(rec), "changed": changed, "history": _history(app, bid)}
    if path == "/books/undo":
        rec, back = cat.undo(bid)
        _calibre_push(app, rec, back)
        return {"book": editable(rec), "restored": back, "history": _history(app, bid)}
    if path == "/books/coverset":
        if data.get("url"):
            if not s["openlibrary_enabled"]:
                raise PermissionError("Open Library look-ups are off")
            raw, _ = book_metadata.fetch_cover(str(data["url"]))
        else:
            m = re.match(r"^data:image/(jpeg|png|webp|gif);base64,(.+)$", str(data.get("data") or ""), re.S)
            if not m:
                raise ValueError("Send a JPEG, PNG, WebP or GIF picture")
            raw = base64.b64decode(m.group(2))
        rec, _ = app.importer.set_cover(bid, raw)
        return {"book": editable(rec), "history": _history(app, bid)}
    if path == "/books/lookup":
        src = data.get("source")
        if src == "openlibrary":
            if not s["openlibrary_enabled"]:
                raise PermissionError("Open Library look-ups are off")
            return {"proposal": book_metadata.openlibrary_lookup(rec.get("title", ""), rec.get("authors"), rec.get("isbn", ""))}
        if not s["ao3_enabled"]:
            raise PermissionError("AO3 look-ups are off")
        try:
            if src == "ao3-update":
                return ao3.check_update(rec)
            got = ao3.lookup(data.get("work") or rec.get("work_id") or rec.get("work_url"))
        except ao3.LookupError_ as e:
            return {"error": str(e)}
        if got.get("restricted"):
            return {"restricted": True, "message": "This work is restricted to logged-in users, so it can't be looked "
                                                   "up; the file's own metadata is kept."}
        return {"proposal": got}
    raise KeyError(path)


class _Raw(bytes):
    def __new__(cls, data, ctype):
        o = super().__new__(cls, data)
        o.ctype = ctype
        return o


def _calibre_push(app, rec, changed):
    if rec.get("calibre_id") and changed and app.calibre.enabled():
        try:
            app.calibre.set_metadata(rec["calibre_id"], {k: v for k, v in changed.items() if k != "cover"})
        except Exception as e:
            app.cat.set_raw(rec["id"], calibre_error=str(e)[:300])
