# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""The routes. The shelves, the reader and their data are books_api.py (the same routes as the full setup's
bookshelf.py, so the shelf and reader scripts are shared files); this module adds what only this app has: the upload
page, settings, the password, the JSON list API and serving the static files.

Pages:  /books/library (also /)  /books/shelf  /books/audio      the shelves (static/books3d.js), see books_api.py
        /books/read?id=   the reader (static/booksread.js)        /listen/<id>  the audiobook player on its own
        /upload  /settings  /login
API (JSON): GET /api/books?view=&q=&hide_finished=&hide_sequels=&fandom=&rating=&status=&relationship=
        POST /api/upload (raw body, X-Filename, optional X-Group) | /api/upload/finish {group, name}
"""
import re
import zipfile
import posixpath
import xml.etree.ElementTree as ET
from pathlib import Path

from . import audiobooks, books_api, book_metadata, filters, pages, settings as settings_mod, tailscale
from .book_import import Refused, safe_join

STATIC_FILES = {"books3d.js", "books3d.css", "booksread.js", "upload.js", "player.js", "theme.css", "favicon.svg"}
TEXT = "text/plain; charset=utf-8"


def static(h, name):
    from .server import STATIC
    if name in STATIC_FILES:
        return h.send_file(STATIC / name)
    # foliate-js, the reader's engine (static/foliate/, MIT licence, see its LICENSE)
    if re.fullmatch(r"foliate/(vendor/(pdfjs/)?)?[\w.-]+\.(js|mjs|css|txt)|foliate/LICENSE", name) and ".." not in name:
        p = STATIC / name
        if p.is_file():
            return h.send_file(p, "text/javascript" if p.suffix in (".js", ".mjs") else None)
    return h.send(404, "Not found", TEXT)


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
    if books_api.get(h, path, q):
        return
    if path in ("/list", "/series", "/fics", "/search", "/shelf"):   # older addresses: the layouts are on the shelf now
        return h.redirect("/books/library")
    if path == "/api/books":
        v = q.get("view", "shelf")
        if v not in filters.VIEWS:
            return h.json(400, {"error": "unknown view"})
        return h.json(200, filters.view(cat.all(), v, _opts(q), s["shelf_shows"]))
    m = re.match(r"^/listen/(\d+)$", path)
    if m:
        rec = _book(h, m.group(1))
        if rec:
            from .library_state import person_of
            place = audiobooks.place_for(cat, rec["id"], h.app.state, person_of(h.ident)[0])
            h.send(200, pages.listen_page(s, csrf, rec, place, h.role))
        return
    if path == "/upload":
        return _owner(h) and h.send(200, pages.upload_page(s, csrf, h.role))
    if path == "/settings":
        return _owner(h) and h.send(200, _settings_html(h))
    return h.send(404, pages.message_page(s, csrf, "Not found", "There's no page here."))


def serve_book_file(h, rec, n, inline=False):
    """One of a book's files. PDFs and audio may show in the browser; anything else always downloads; nothing is run."""
    p = _file_path(h, rec, n)
    if not p or not p.is_file():
        return h.send(404, "No file", TEXT)
    name = rec["files"][n].get("orig") or p.name
    ext = p.suffix.lower()
    inline = inline and ext in (".pdf", ".mp3", ".m4b", ".m4a")
    ctype = {".pdf": "application/pdf", ".mp3": "audio/mpeg", ".m4b": "audio/mp4", ".m4a": "audio/mp4"}.get(ext, "application/octet-stream")
    return h.send_file(p, ctype if inline else "application/octet-stream", name, inline,
                       csp=None if ext == ".pdf" else "default-src 'none'; media-src 'self'")


def _settings_html(h, msg=""):
    s = h.app.settings
    ts = tailscale.status()
    serving = bool(ts.get("running") and tailscale.serving_target(tailscale.serve_status(), s["tailscale_https_port"]).rstrip("/")
                   == "http://127.0.0.1:%d" % s["port"])
    return pages.settings_page(s, h.csrf(), h.role, ts, serving, msg)


# ---- the EPUB reader's parts, straight out of the zip ----


def post(h, path, q):
    s, cat = h.app.settings, h.app.cat
    if books_api.post(h, path, q):
        return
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
    return h.json(404, {"error": "no such call"})
