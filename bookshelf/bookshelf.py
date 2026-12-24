# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""The pages and the API. Mirrors the dashboard's bookshelf.py (get / post / upload / dupcheck), with the parts the
dashboard keeps elsewhere (the book page's editor, settings, the reader and player) beside them.

Pages:  /  /list  /series  /fics  /audio  /search?q=   the shelves (static/books3d.js)
        /book/<id>      the book page: everything about it, editable in place (static/bookpage.js)
        /read/<id>      the reader (EPUB in a script-free frame; PDF in the browser's viewer)
        /listen/<id>    the audiobook player, which remembers its place
        /upload  /settings  /login
API (JSON): GET /api/books?view=&q=&hide_finished=&hide_sequels=&fandom=&rating=&status=&relationship=
        GET /api/book/<id>                           record, edit history, place
        POST /api/book/<id>/edit {fields, only_empty} | /undo | /finished {finished} | /cover (image body)
        POST /api/book/<id>/openlibrary | /ao3 {work} | /ao3-update | /cover-url {url} | /place {part, t, ended}
        POST /api/upload (raw body, X-Filename, optional X-Group) | /api/upload/finish {group, name}
"""
import re
import zipfile
import posixpath
import xml.etree.ElementTree as ET
from pathlib import Path

from . import ao3, audiobooks, book_metadata, filters, pages, settings as settings_mod, tailscale
from .book_import import Refused, safe_join

STATIC_FILES = {"books3d.js", "books3d.css", "bookpage.js", "upload.js", "player.js", "reader.js", "theme.css",
                "favicon.svg"}
TEXT = "text/plain; charset=utf-8"


def static(h, name):
    if name not in STATIC_FILES:
        return h.send(404, "Not found", TEXT)
    from .server import STATIC
    return h.send_file(STATIC / name)


def _owner(h):
    if h.role != "owner":
        h.send(403, "Only the library's owner can do that.", TEXT)
        return False
    return True


def _book(h, bid):
    rec = h.app.cat.get(bid) if str(bid).isdigit() else None
    if not rec:
        h.send(404, pages.message_page(h.app.settings, h.csrf(), "Not found", "No such book."))
    return rec


def _file_path(h, rec, n=0):
    files = rec.get("files") or []
    if not 0 <= n < len(files):
        return None
    f = files[n]
    if f.get("external"):   # a book in the Calibre library: only ever inside that folder
        root = h.app.settings["calibre_library"]
        return safe_join(root, Path(f["path"]).resolve().relative_to(Path(root).resolve())) if root else None
    return safe_join(h.app.settings.library_dir, f["path"])


def login(h, method, path):
    s = h.app.settings
    if path == "/logout":
        return h.redirect("/", {"Set-Cookie": "bs_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"})
    if method == "GET":
        return h.send(200, pages.login_page(s, h.csrf()))
    form = getattr(h, "_form", {})
    if s["password_hash"] and s.check_password(form.get("password", "")):
        return h.redirect("/", {"Set-Cookie": "bs_session=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Strict"
                                % (h.app.session_token(), 30 * 86400)})
    return h.send(401, pages.login_page(s, h.csrf(), "That password isn't right."))


def _opts(q):
    on = lambda k: q.get(k) in ("1", "true", "on")
    return {"q": q.get("q", ""), "hide_finished": on("hide_finished"), "hide_sequels": on("hide_sequels"),
            "fandom": q.get("fandom", ""), "rating": q.get("rating", ""), "status": q.get("status", ""),
            "relationship": q.get("relationship", "")}


def get(h, path, q):
    s, cat, csrf = h.app.settings, h.app.cat, h.csrf()
    modes = {"/": "shelf", "/list": "list", "/audio": "audio", "/fics": "fics", "/search": "search"}
    if path in modes:
        return h.send(200, pages.shelf_page(s, csrf, modes[path], h.role, q.get("q", "")))
    if path == "/series":
        return h.send(200, pages.series_page(s, csrf, h.role))
    if path == "/api/books":
        v = q.get("view", "shelf")
        if v not in filters.VIEWS:
            return h.json(400, {"error": "unknown view"})
        out = filters.view(cat.all(), v, _opts(q), s["shelf_shows"])
        return h.json(200, out)
    m = re.match(r"^/book/(\d+)$", path)
    if m:
        rec = _book(h, m.group(1))
        return rec and h.send(200, pages.book_page(s, csrf, rec, h.role))
    m = re.match(r"^/api/book/(\d+)$", path)
    if m:
        rec = _book(h, m.group(1))
        if rec:
            out = dict(rec)
            out.pop("dir", None)
            out["files"] = [{"n": i, "name": f.get("orig") or Path(f["path"]).name, "fmt": f.get("fmt"), "size": f.get("size")}
                            for i, f in enumerate(rec.get("files") or [])]
            h.json(200, {"book": out, "history": cat.history(rec["id"]), "place": cat.place(rec["id"]),
                         "calibre": bool(rec.get("calibre_id"))})
        return
    if path == "/books/cover":
        rec = _book(h, q.get("id", ""))
        if not rec:
            return
        if rec.get("cover"):
            p = safe_join(s.library_dir, rec["cover"])
        elif rec.get("cover_external") and s["calibre_library"]:
            root = Path(s["calibre_library"]).resolve()
            p = safe_join(root, Path(rec["cover_external"]).resolve().relative_to(root))
        else:
            return h.send(404, "No cover", TEXT)
        if not p.is_file() or not book_metadata.image_ext(p.read_bytes()[:16]):
            return h.send(404, "No cover", TEXT)
        return h.send_file(p, csp="default-src 'none'")
    if path == "/books/file":
        rec = _book(h, q.get("id", ""))
        if not rec:
            return
        n = int(q.get("n", "0")) if q.get("n", "0").isdigit() else -1
        p = _file_path(h, rec, n)
        if not p or not p.is_file():
            return h.send(404, "No file", TEXT)
        name = rec["files"][n].get("orig") or p.name
        ext = p.suffix.lower()
        # PDFs and audio may show in the browser; anything else always downloads. Nothing is ever run here.
        inline = q.get("inline") == "1" and ext in (".pdf", ".mp3", ".m4b", ".m4a")
        ctype = {".pdf": "application/pdf", ".mp3": "audio/mpeg", ".m4b": "audio/mp4", ".m4a": "audio/mp4"}.get(ext, "application/octet-stream")
        return h.send_file(p, ctype if inline else "application/octet-stream", name, inline,
                           csp=None if ext == ".pdf" else "default-src 'none'; media-src 'self'")
    m = re.match(r"^/read/(\d+)$", path)
    if m:
        rec = _book(h, m.group(1))
        if not rec:
            return
        fmts = [f.get("fmt") for f in rec.get("files") or []]
        if "epub" in fmts:
            return h.send(200, pages.reader_page(s, csrf, rec, _spine(h, rec, fmts.index("epub")), h.role))
        if "pdf" in fmts:
            return h.redirect("/books/file?id=%d&n=%d&inline=1" % (rec["id"], fmts.index("pdf")))
        if "html" in fmts:
            return h.redirect("/epub/%d/%d/_html" % (rec["id"], fmts.index("html")))
        return h.redirect("/books/file?id=%d&n=0" % rec["id"])
    m = re.match(r"^/epub/(\d+)/(\d+)/(.+)$", path)
    if m:
        return _epub_part(h, m.group(1), int(m.group(2)), m.group(3))
    m = re.match(r"^/listen/(\d+)$", path)
    if m:
        rec = _book(h, m.group(1))
        return rec and h.send(200, pages.listen_page(s, csrf, rec, cat.place(rec["id"]), h.role))
    if path == "/upload":
        return _owner(h) and h.send(200, pages.upload_page(s, csrf, h.role))
    if path == "/settings":
        return _owner(h) and h.send(200, _settings_html(h))
    return h.send(404, pages.message_page(s, csrf, "Not found", "There's no page here."))


def _settings_html(h, msg=""):
    s = h.app.settings
    ts = tailscale.status()
    serving = bool(ts.get("running") and tailscale.serving_target(tailscale.serve_status(), s["tailscale_https_port"]).rstrip("/")
                   == "http://127.0.0.1:%d" % s["port"])
    return pages.settings_page(s, h.csrf(), h.role, ts, serving, msg)


# ---- the EPUB reader's parts, straight out of the zip ----
def _spine(h, rec, n):
    p = _file_path(h, rec, n)
    out = []
    with zipfile.ZipFile(p) as z:
        names = set(z.namelist())
        opf = ""
        if "META-INF/container.xml" in names:
            c = ET.fromstring(z.read("META-INF/container.xml"))
            rf = c.find(".//{urn:oasis:names:tc:opendocument:xmlns:container}rootfile")
            opf = rf.get("full-path", "") if rf is not None else ""
        if opf not in names:
            return out
        o = ET.fromstring(z.read(opf))
        ns = "{http://www.idpf.org/2007/opf}"
        base = posixpath.dirname(opf)
        items = {i.get("id"): i.get("href") for i in o.iter(ns + "item")}
        for ref in o.iter(ns + "itemref"):
            href = items.get(ref.get("idref"))
            if href:
                out.append("/epub/%d/%d/%s" % (rec["id"], n, posixpath.normpath(posixpath.join(base, href))))
    return out


def _epub_part(h, bid, n, inner):
    rec = _book(h, bid)
    if not rec:
        return
    p = _file_path(h, rec, n)
    if not p or not p.is_file():
        return h.send(404, "No file", TEXT)
    if inner == "_html" and p.suffix.lower() in (".html", ".htm"):
        return h.send_file(p, "text/html; charset=utf-8", csp=BOOK_CSP_SANDBOX)
    inner = posixpath.normpath(inner.split("#")[0])
    try:
        with zipfile.ZipFile(p) as z:
            if inner not in z.namelist():          # only names the zip itself holds: no paths on disk at all
                return h.send(404, "Not in this book", TEXT)
            data = z.read(inner)
    except zipfile.BadZipFile:
        return h.send(400, "Not a readable EPUB", TEXT)
    ext = posixpath.splitext(inner)[1].lower()
    ctype = {".xhtml": "application/xhtml+xml", ".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8",
             ".css": "text/css", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif",
             ".svg": "image/svg+xml", ".webp": "image/webp", ".ttf": "font/ttf", ".otf": "font/otf",
             ".woff": "font/woff", ".woff2": "font/woff2"}.get(ext, "application/octet-stream")
    return h.send(200, data, ctype, csp=BOOK_CSP_SANDBOX)


BOOK_CSP_SANDBOX = ("sandbox allow-same-origin; default-src 'self'; script-src 'none'; object-src 'none'; "
                    "style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; frame-ancestors 'self'")


def post(h, path, q):
    s, cat = h.app.settings, h.app.cat
    if path == "/api/upload":
        if not _owner(h):
            return
        from urllib.parse import unquote
        n = int(h.headers.get("Content-Length") or 0)
        name = unquote(h.headers.get("X-Filename") or "")
        try:
            staged = h.app.importer.receive(h.rfile, n, name, h.headers.get("X-Group") or "")
            if h.headers.get("X-Group"):
                return h.json(200, {"ok": True, "staged": True})
            rec = h.app.importer.ingest(staged, Path(name.replace("\\", "/")).name)
        except Refused as e:
            if e.status == 413:
                h.close_connection = True
            return h.json(e.status, {"error": str(e), "dup": e.dup})
        return h.json(200, {"ok": True, "book": {"id": rec["id"], "title": rec["title"], "authors": rec.get("authors")}})
    if path.startswith("/settings"):
        if not _owner(h):
            return
        form = getattr(h, "_form", {})
        if path == "/settings":
            s.update(settings_mod.clean_form(form, s))
            return h.send(200, _settings_html(h, "Saved. A new port or Tailscale switch takes effect when the app restarts."))
        if path == "/settings/password":
            s.set_password(form.get("password", ""))
            return h.send(200, _settings_html(h, "Password saved." if form.get("password") else "Password removed."))
        if path == "/settings/tailscale":
            try:
                if form.get("action") == "on":
                    r = tailscale.serve_on(s["port"], s["tailscale_https_port"])
                else:
                    r = tailscale.serve_off(s["tailscale_https_port"])
                msg = "Tailscale: %s." % r
            except (RuntimeError, OSError) as e:
                msg = "Tailscale: %s" % e
            return h.send(200, _settings_html(h, msg))
        if path == "/settings/import-calibre":
            try:
                r = h.app.importer.import_calibre()
                msg = "Imported %(added)d books from Calibre; %(skipped)d were already here." % r
            except (Refused, RuntimeError, OSError, ValueError) as e:
                msg = "Calibre import: %s" % e
            return h.send(200, _settings_html(h, msg))
    m = re.match(r"^/api/book/(\d+)/cover$", path)
    if m:   # the picture is the raw body
        if not _owner(h):
            return
        if not cat.get(m.group(1)):
            return h.json(404, {"error": "no such book"})
        n = int(h.headers.get("Content-Length") or 0)
        if n > 20 * 1024 * 1024:
            h.close_connection = True
            return h.json(413, {"error": "Cover over 20 MB"})
        try:
            rec, _ = h.app.importer.set_cover(int(m.group(1)), h.rfile.read(n))
        except Refused as e:
            return h.json(e.status, {"error": str(e)})
        return h.json(200, {"book": rec, "history": cat.history(rec["id"])})
    try:
        data = h.body_json()
    except ValueError as e:
        return h.json(400, {"error": str(e)})
    if path == "/api/upload/finish":
        if not _owner(h):
            return
        try:
            rec = h.app.importer.finish_group(data.get("group", ""), data.get("name", ""))
        except Refused as e:
            return h.json(e.status, {"error": str(e), "dup": e.dup})
        return h.json(200, {"ok": True, "book": {"id": rec["id"], "title": rec["title"]}})
    m = re.match(r"^/api/book/(\d+)/([a-z0-9-]+)$", path)
    if not m:
        return h.json(404, {"error": "no such call"})
    bid, act = int(m.group(1)), m.group(2)
    rec = cat.get(bid)
    if not rec:
        return h.json(404, {"error": "no such book"})
    if act == "place":     # saving your own place is reading, not editing
        try:
            place, rec = audiobooks.save_place(cat, bid, data)
        except (KeyError, ValueError) as e:
            return h.json(400, {"error": str(e)})
        return h.json(200, {"place": place, "finished": rec.get("finished_at") or ""})
    if not _owner(h):
        return
    if act == "edit":
        try:
            rec, changed = cat.edit(bid, data.get("fields") or {}, bool(data.get("only_empty")))
        except ValueError as e:
            return h.json(400, {"error": str(e)})
        _calibre_push(h, rec, changed)
        return h.json(200, {"book": rec, "changed": changed, "history": cat.history(bid)})
    if act == "undo":
        rec, back = cat.undo(bid)
        _calibre_push(h, rec, back)
        return h.json(200, {"book": rec, "restored": back, "history": cat.history(bid)})
    if act == "finished":
        rec = cat.set_finished(bid, bool(data.get("finished")), data.get("date") if re.match(r"^\d{4}-\d{2}-\d{2}$", str(data.get("date") or "")) else None)
        return h.json(200, {"finished": rec.get("finished_at") or ""})
    if act == "openlibrary":
        if not s["openlibrary_enabled"]:
            return h.json(403, {"error": "Open Library look-ups are off (Settings)."})
        try:
            got = book_metadata.openlibrary_lookup(rec.get("title", ""), rec.get("authors"), rec.get("isbn", ""))
        except Exception as e:
            return h.json(502, {"error": "Open Library didn't answer: %s" % type(e).__name__})
        return h.json(200, {"proposal": got})
    if act == "cover-url":
        if not s["openlibrary_enabled"]:
            return h.json(403, {"error": "Open Library look-ups are off (Settings)."})
        try:
            data_, _ = book_metadata.fetch_cover(str(data.get("url", "")))
            rec, changed = h.app.importer.set_cover(bid, data_)
        except (ValueError, Refused, OSError) as e:
            return h.json(400, {"error": str(e)})
        return h.json(200, {"book": rec, "history": cat.history(bid)})
    if act in ("ao3", "ao3-update"):
        if not s["ao3_enabled"]:
            return h.json(403, {"error": "AO3 look-ups are off (Settings)."})
        try:
            if act == "ao3":
                got = ao3.lookup(data.get("work") or rec.get("work_id") or rec.get("work_url"))
                if got.get("restricted"):
                    return h.json(200, {"restricted": True, "message": "This work is restricted to logged-in users, "
                                        "so it can't be looked up; the file's own metadata is kept."})
                return h.json(200, {"proposal": got})
            return h.json(200, ao3.check_update(rec))
        except ao3.LookupError_ as e:
            return h.json(200, {"error": str(e)})
    return h.json(404, {"error": "no such call"})


def _calibre_push(h, rec, changed):
    if rec.get("calibre_id") and changed and h.app.calibre.enabled():
        try:
            h.app.calibre.set_metadata(rec["calibre_id"], {k: v for k, v in changed.items() if k != "cover"})
        except Exception as e:
            h.app.cat.set_raw(rec["id"], calibre_error=str(e)[:300])
