# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""The web server: standard library only. Listens on 127.0.0.1 (Tailscale serve brings the tailnet to it).

Every request: the Host must be localhost or a *.ts.net name; the asker's role comes from tailscale.role(); every
POST needs the CSRF token (the bs_csrf cookie, echoed in the X-CSRF-Token header or a csrf form field) and a matching
Origin when the browser sends one. Responses carry a strict Content-Security-Policy.
"""
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import threading
import time
import traceback
import urllib.parse
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import tailscale
from .book_import import Importer
from .calibre_books import Calibre
from .catalogue import Catalogue
from .covers import Covers
from .library_state import State
from .voice import Voice
from .settings import Settings

STATIC = Path(__file__).resolve().parent.parent / "static"
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://covers.openlibrary.org; "
       "media-src 'self' blob:; connect-src 'self'; frame-src 'self'; object-src 'none'; base-uri 'none'; "
       "form-action 'self'; frame-ancestors 'self'")
# book text shown in the reader's frame: no scripts at all
BOOK_CSP = "default-src 'self'; script-src 'none'; object-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; frame-ancestors 'self'"
SESSION_DAYS = 30
mimetypes.add_type("application/epub+zip", ".epub")
mimetypes.add_type("audio/mp4", ".m4b")
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("image/svg+xml", ".svg")


class App:
    def __init__(self, data_dir):
        self.settings = Settings(data_dir)
        self.cat = Catalogue(self.settings.data_dir / "catalogue.sqlite")
        self.calibre = Calibre(self.settings)
        self.importer = Importer(self.settings, self.cat, self.calibre)
        self.state = State(self.cat)                  # Bookshelf, marks, reports, each person's places
        self.covers = Covers(self.settings.data_dir)  # thumbnails and cover colours (needs Pillow; optional)
        self.voice = Voice(self.settings)             # read aloud (optional)

    # signed session cookie for the optional password
    def session_token(self):
        exp = str(int(time.time()) + SESSION_DAYS * 86400)
        sig = hmac.new(self.settings["secret"].encode(), ("s|" + exp).encode(), hashlib.sha256).hexdigest()
        return exp + "." + sig

    def session_ok(self, tok):
        try:
            exp, sig = (tok or "").split(".")
        except ValueError:
            return False
        good = hmac.new(self.settings["secret"].encode(), ("s|" + exp).encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(good, sig) and int(exp) > time.time()


class _Counted:
    """The request body, counted, so an early answer can still read off what's left (Windows resets otherwise)."""

    def __init__(self, f, n):
        self.f, self.left = f, n

    def read(self, n=-1):
        n = self.left if n is None or n < 0 else min(n, self.left)
        b = self.f.read(n) if n > 0 else b""
        self.left -= len(b)
        return b

    def __getattr__(self, name):   # close() and the rest, from the real stream
        return getattr(self.f, name)

    def drain(self, cap=64 * 1024 * 1024):
        if self.left > cap:
            return False
        while self.left > 0:
            if not self.read(1 << 20):
                break
        return True


class Handler(BaseHTTPRequestHandler):
    server_version = "bookshelf"
    sys_version = ""
    app = None   # set by make_server

    def log_message(self, fmt, *args):   # quiet: no request log with names or paths
        pass

    # ---- helpers ----
    def cookie(self, name):
        c = cookies.SimpleCookie()
        try:
            c.load(self.headers.get("Cookie") or "")
        except cookies.CookieError:
            return ""
        return c[name].value if name in c else ""

    def csrf(self):
        tok = self.cookie("bs_csrf")
        if not re.match(r"^[a-f0-9]{32}$", tok or ""):
            tok = getattr(self, "_new_csrf", None) or secrets.token_hex(16)
            self._new_csrf = tok
        return tok

    def send(self, status, body, ctype="text/html; charset=utf-8", headers=None, csp=CSP):
        if isinstance(self.rfile, _Counted) and self.rfile.left and not self.rfile.drain():
            self.close_connection = True
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self._common(csp)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _common(self, csp):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Cache-Control", "no-store" if not self.path.startswith("/static/") else "max-age=300")
        if csp:
            self.send_header("Content-Security-Policy", csp)
        if getattr(self, "_new_csrf", None):
            self.send_header("Set-Cookie", "bs_csrf=%s; Path=/; SameSite=Strict; HttpOnly" % self._new_csrf)

    def json(self, status, data):
        self.send(status, json.dumps(data, ensure_ascii=False), "application/json; charset=utf-8")

    def redirect(self, to, extra=None):
        self.send_response(303)
        self.send_header("Location", to)
        self.send_header("Content-Length", "0")
        self._common(CSP)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def send_file(self, path, ctype=None, download_name=None, inline=False, csp=None):
        """A file with Range support (the audio player seeks with it)."""
        p = Path(path)
        size = p.stat().st_size
        ctype = ctype or mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        start, end, status = 0, size - 1, 200
        rng = self.headers.get("Range") or ""
        m = re.match(r"^bytes=(\d*)-(\d*)$", rng.strip())
        if m and size:
            a, b = m.groups()
            if a:
                start, end = int(a), min(int(b), size - 1) if b else size - 1
            elif b:
                start, end = max(0, size - int(b)), size - 1
            if start > end or start >= size:
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % size)
                self.send_header("Content-Length", "0")
                self._common(None)
                self.end_headers()
                return
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if status == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        if download_name:
            q = urllib.parse.quote(download_name)
            self.send_header("Content-Disposition", "%s; filename*=UTF-8''%s" % ("inline" if inline else "attachment", q))
        self._common(csp)
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(p, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 20, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (ConnectionError, OSError):
                    return
                left -= len(chunk)

    def body_json(self, cap=2 * 1024 * 1024):
        n = int(self.headers.get("Content-Length") or 0)
        if n > cap:
            raise ValueError("Request too large")
        raw = self.rfile.read(n) if n else b""
        ct = self.headers.get("Content-Type") or ""
        if ct.startswith("application/x-www-form-urlencoded"):
            out = {}
            for k, v in urllib.parse.parse_qsl(raw.decode("utf-8", "replace"), keep_blank_values=True):
                if k in out:
                    out[k] = out[k] if isinstance(out[k], list) else [out[k]]
                    out[k].append(v)
                else:
                    out[k] = v
            if "allowed_types" in out and not isinstance(out["allowed_types"], list):
                out["allowed_types"] = [out["allowed_types"]]
            return out
        return json.loads(raw.decode("utf-8") or "{}") if raw else {}

    # ---- who ----
    def who(self):
        ident = tailscale.identity(self.client_address[0], self.headers)
        return tailscale.role(self.app.settings, ident, self.app.session_ok(self.cookie("bs_session"))), ident

    def origin_ok(self):
        o = self.headers.get("Origin")
        if not o or o == "null":
            return o != "null"
        host = self.headers.get("Host") or ""
        return urllib.parse.urlparse(o).netloc.lower() == host.lower()

    # ---- dispatch ----
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def _dispatch(self, method):
        from . import bookshelf as routes
        if method == "POST":
            try:
                self.rfile = _Counted(self.rfile, int(self.headers.get("Content-Length") or 0))
            except ValueError:
                return self.send(400, "Bad Content-Length", "text/plain; charset=utf-8")
        try:
            if not tailscale.allowed_host(self.headers.get("Host"), self.app.settings["lan_bind"], self.app.settings["allowed_hosts"]):
                return self.send(421, "Unknown host name", "text/plain; charset=utf-8")
            u = urllib.parse.urlsplit(self.path)
            path, q = urllib.parse.unquote(u.path), dict(urllib.parse.parse_qsl(u.query))
            if path == "/healthz":
                return self.send(200, "ok", "text/plain; charset=utf-8")
            if path.startswith("/static/"):
                return routes.static(self, path[len("/static/"):])
            role, ident = self.who()
            if method == "POST":
                given = self.headers.get("X-CSRF-Token") or ""
                tok = self.cookie("bs_csrf")
                is_form = (self.headers.get("Content-Type") or "").startswith("application/x-www-form-urlencoded")
                if is_form:
                    self._form = self.body_json()
                    given = given or self._form.get("csrf", "")
                if not tok or not hmac.compare_digest(tok, str(given)) or not self.origin_ok():
                    return self.send(403, "Missing or wrong CSRF token. Reload the page and try again.", "text/plain; charset=utf-8")
            if path in ("/login", "/logout"):
                return routes.login(self, method, path)
            if role is None:
                if self.app.settings["password_hash"]:
                    return self.redirect("/login") if method == "GET" else self.send(401, "Log in first", "text/plain; charset=utf-8")
                return self.send(403, "You don't have access to this library. Ask its owner to add your Tailscale login.",
                                 "text/plain; charset=utf-8")
            self.role, self.ident = role, ident
            return routes.get(self, path, q) if method == "GET" else routes.post(self, path, q)
        except BrokenPipeError:
            pass
        except Exception as e:   # never show a traceback to the browser (it would hold paths)
            if os.environ.get("BOOKSHELF_DEBUG"):
                traceback.print_exc()
            try:
                self.send(500, "Something went wrong: %s" % type(e).__name__, "text/plain; charset=utf-8")
            except Exception:
                pass


def make_server(app, host="127.0.0.1", port=8150):
    srv = ThreadingHTTPServer((host, port), type("BoundHandler", (Handler,), {"app": app}))
    srv.daemon_threads = True
    return srv


def serve_in_thread(app, port=0):
    """For tests: a server on a free port, in the background. Returns (server, port)."""
    srv = make_server(app, "127.0.0.1", port)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, srv.server_address[1]
