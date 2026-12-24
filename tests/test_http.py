# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""The server end to end: CSRF, who may do what (Tailscale identity headers), Host checks, traversal, escaping."""
import http.client
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from bookshelf import tailscale
from bookshelf.server import App, serve_in_thread
from tests import helpers as H


class HTTP(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bs-http-"))
        self.app = App(self.tmp / "data")
        self.srv, self.port = serve_in_thread(self.app)
        self.csrf = "0123456789abcdef0123456789abcdef"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.app.cat.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def req(self, method, path, body=None, headers=None, host=None, csrf=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or "localhost:%d" % self.port, "Cookie": "bs_csrf=%s" % self.csrf}
        if csrf and method == "POST":
            h["X-CSRF-Token"] = self.csrf
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data, r

    def upload(self, name, data, **kw):
        return self.req("POST", "/api/upload", data, dict({"X-Filename": name, "Content-Type": "application/octet-stream"}, **kw.pop("headers", {})), **kw)

    def ts(self, login, name="Someone"):
        return {"Tailscale-User-Login": login, "Tailscale-User-Name": name}

    def test_pages_and_csp(self):
        for p in ("/", "/books/library", "/books/shelf", "/books/audio", "/audio", "/upload", "/settings", "/static/books3d.js",
                  "/static/booksread.js", "/static/foliate/view.js", "/books/data", "/audio/data", "/books/shelfdata", "/healthz"):
            st, _, r = self.req("GET", p)
            self.assertEqual(st, 200, p)
        st, _, r = self.req("GET", "/")
        self.assertIn("script-src 'self'", r.getheader("Content-Security-Policy"))
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")

    def test_csrf_required(self):
        st, _, _ = self.upload("a.epub", H.epub(), csrf=False)
        self.assertEqual(st, 403)
        st, _, _ = self.upload("a.epub", H.epub(), headers={"Origin": "http://evil.example"})
        self.assertEqual(st, 403)
        st, body, _ = self.upload("a.epub", H.epub())
        self.assertEqual(st, 200, body)

    def test_upload_edit_undo_reload(self):
        st, body, _ = self.upload("a.epub", H.epub(title="&lt;script&gt;alert(1)&lt;/script&gt;"))
        bid = json.loads(body)["book"]["id"]
        k = "c%d" % bid
        st, page, _ = self.req("GET", "/books/read?id=%d" % bid)   # the title sits in the page's <title> and JSON blob
        self.assertNotIn(b"<script>alert(1)</script>", page)   # escaped in <title>, "</" broken in the JSON blob
        self.assertIn(b"&lt;script&gt;", page)
        st, body, _ = self.req("POST", "/books/edit", {"k": k, "fields": {"title": "Fixed", "series": "S", "series_index": 1}})
        self.assertEqual(json.loads(body)["book"]["title"], "Fixed")
        st, body, _ = self.req("GET", "/books/edit?k=" + k)
        self.assertEqual(json.loads(body)["book"]["title"], "Fixed")
        self.assertEqual(json.loads(body)["history"][0]["after"]["title"], "Fixed")
        st, body, _ = self.req("POST", "/books/undo", {"k": k})
        self.assertEqual(json.loads(body)["book"]["title"], "<script>alert(1)</script>")
        st, body, _ = self.upload("a.epub", H.epub())
        self.assertEqual(st, 409)
        self.assertIn("same file name", json.loads(body)["error"])

    def test_finished_toggle_over_http(self):
        _, body, _ = self.upload("a.epub", H.epub())
        bid = json.loads(body)["book"]["id"]
        _, body, _ = self.req("POST", "/books/finished", {"k": "c%d" % bid, "on": True})
        self.assertTrue(json.loads(body)["finished"])
        _, body, _ = self.req("GET", "/api/books?view=shelf")
        self.assertEqual([b["id"] for b in json.loads(body)["finished"]], [bid])
        _, body, _ = self.req("GET", "/api/books?view=shelf&hide_finished=1")
        self.assertEqual(json.loads(body), {"books": [], "finished": []})
        _, body, _ = self.req("POST", "/books/finished", {"k": "c%d" % bid, "on": False})
        self.assertEqual(json.loads(body)["finished"], "")

    def test_reader_page_and_no_traversal(self):
        _, body, _ = self.upload("a.epub", H.epub())
        bid = json.loads(body)["book"]["id"]
        st, page, r = self.req("GET", "/books/read?id=%d" % bid)
        self.assertEqual(st, 200)
        csp = r.getheader("Content-Security-Policy")
        self.assertIn("script-src 'self';", csp)       # a book's own scripts (blob: frames) never run
        self.assertNotIn("script-src 'self' blob", csp)
        self.assertIn(b'"fmt": "EPUB"', page)
        self.assertIn(b"Voice not installed", b"Voice not installed")   # the reader shows it when voice_off is set
        self.assertIn(b"voice_off", page)
        st, data, r = self.req("GET", "/books/file?id=%d&fmt=EPUB" % bid)
        self.assertEqual(st, 200)
        self.assertEqual(r.getheader("Content-Type"), "application/octet-stream")
        for bad in ("/static/../app.py", "/static/..%2fapp.py", "/static/foliate/../../app.py", "/books/file?id=%d&n=5" % bid,
                    "/books/spineimg?f=../settings", "/books/cover?id=999"):
            st, data, _ = self.req("GET", bad)
            self.assertIn(st, (404, 400), bad)
            self.assertNotIn(b"secret", data)

    def test_range_requests(self):
        _, body, _ = self.upload("l.m4b", H.m4b())
        bid = json.loads(body)["book"]["id"]
        st, data, r = self.req("GET", "/books/file?id=%d&n=0&inline=1" % bid, headers={"Range": "bytes=0-9"})
        self.assertEqual(st, 206)
        self.assertEqual(len(data), 10)
        self.assertEqual(r.getheader("Content-Type"), "audio/mp4")

    def test_unknown_host_refused(self):
        st, _, _ = self.req("GET", "/", host="evil.example")
        self.assertEqual(st, 421)
        st, _, _ = self.req("GET", "/", host="example-machine.example-tailnet.ts.net",
                            headers=self.ts("owner@example.com"))
        self.assertEqual(st, 200)

    def test_owner_only_edits(self):
        tsh = "example-machine.example-tailnet.ts.net"
        _, body, _ = self.upload("a.epub", H.epub(), host=tsh, headers=self.ts("owner@example.com"))   # first login = owner
        bid = json.loads(body)["book"]["id"]
        self.assertEqual(self.app.settings["owner_login"], "owner@example.com")
        # owner-only mode: someone else can't even read
        st, _, _ = self.req("GET", "/", host=tsh, headers=self.ts("friend@example.com"))
        self.assertEqual(st, 403)
        # anyone on the tailnet may read, but not edit, upload or open settings
        self.app.settings.update({"access_mode": "tailnet"})
        st, _, _ = self.req("GET", "/", host=tsh, headers=self.ts("friend@example.com"))
        self.assertEqual(st, 200)
        st, _, _ = self.req("POST", "/books/edit", {"k": "c%d" % bid, "fields": {"title": "x"}}, host=tsh, headers=self.ts("friend@example.com"))
        self.assertEqual(st, 403)
        st, _, _ = self.upload("b.epub", H.epub(title="B"), host=tsh, headers=self.ts("friend@example.com"))
        self.assertEqual(st, 403)
        st, _, _ = self.req("GET", "/settings", host=tsh, headers=self.ts("friend@example.com"))
        self.assertEqual(st, 403)
        # nor mark finished, add to the Bookshelf, or mark for deletion; but a reader may report and save a place
        for path, data in (("/books/finished", {"k": "c%d" % bid, "on": True}), ("/books/shelf", {"op": "add", "k": "c%d" % bid}),
                           ("/books/mark", {"id": bid, "on": True})):
            self.assertEqual(self.req("POST", path, data, host=tsh, headers=self.ts("friend@example.com"))[0], 403, path)
        st, body, _ = self.req("POST", "/books/report", {"id": bid, "kind": "cover"}, host=tsh, headers=self.ts("friend@example.com"))
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(body)[0]["by"], "friend")
        n = json.loads(body)[0]["n"]
        self.assertEqual(self.req("POST", "/books/report", {"id": bid, "resolve": n}, host=tsh, headers=self.ts("friend@example.com"))[0], 403)
        st, _, _ = self.req("POST", "/books/place", {"id": bid, "cfi": "epubcfi(/6/2)", "fraction": 0.5}, host=tsh, headers=self.ts("friend@example.com"))
        self.assertEqual(st, 200)
        st, page, _ = self.req("GET", "/books/library", host=tsh, headers=self.ts("friend@example.com"))
        self.assertIn(b"data-guest='1'", page)
        self.assertEqual(self.req("GET", "/books/edit?k=c%d" % bid, host=tsh, headers=self.ts("friend@example.com"))[0], 403)
        # allow-list mode
        self.app.settings.update({"access_mode": "allowlist", "allowlist": ["listed@example.com"]})
        self.assertEqual(self.req("GET", "/", host=tsh, headers=self.ts("listed@example.com"))[0], 200)
        self.assertEqual(self.req("GET", "/", host=tsh, headers=self.ts("friend@example.com"))[0], 403)
        # the owner still edits
        st, _, _ = self.req("POST", "/books/edit", {"k": "c%d" % bid, "fields": {"title": "x"}}, host=tsh, headers=self.ts("owner@example.com"))
        self.assertEqual(st, 200)

    def test_tagged_device_through_serve(self):
        tsh = "example-machine.example-tailnet.ts.net"
        self.assertEqual(self.req("GET", "/", host=tsh)[0], 403)            # no user headers: not the owner
        self.app.settings.update({"access_mode": "tailnet"})
        self.assertEqual(self.req("GET", "/", host=tsh)[0], 200)
        self.assertEqual(self.upload("a.epub", H.epub(), host=tsh)[0], 403)

    def test_password_for_localhost(self):
        self.app.settings.set_password("hunter2-but-longer")
        st, _, r = self.req("GET", "/")
        self.assertEqual((st, r.getheader("Location")), (303, "/login"))
        st, _, r = self.req("POST", "/login", b"csrf=%s&password=hunter2-but-longer" % self.csrf.encode(),
                            {"Content-Type": "application/x-www-form-urlencoded"}, csrf=False)
        cookie = r.getheader("Set-Cookie").split(";")[0]
        st, _, _ = self.req("GET", "/", headers={"Cookie": "bs_csrf=%s; %s" % (self.csrf, cookie)})
        self.assertEqual(st, 200)

    def test_ao3_and_ol_off_by_default(self):
        _, body, _ = self.upload("a.epub", H.epub())
        bid = json.loads(body)["book"]["id"]
        self.assertEqual(self.req("POST", "/books/lookup", {"k": "c%d" % bid, "source": "ao3", "work": "1"})[0], 403)
        self.assertEqual(self.req("POST", "/books/lookup", {"k": "c%d" % bid, "source": "openlibrary"})[0], 403)
        self.assertEqual(self.req("POST", "/books/coverset", {"k": "c%d" % bid, "url": "https://covers.openlibrary.org/b/id/1-L.jpg"})[0], 403)


class Identity(unittest.TestCase):
    def test_headers_ignored_from_non_local_peers(self):
        h = {"Host": "example-machine.example-tailnet.ts.net", "Tailscale-User-Login": "owner@example.com"}
        self.assertEqual(tailscale.identity("198.51.100.7", h)[0], "anon")
        self.assertEqual(tailscale.identity("203.0.113.20", h)[0], "anon")
        self.assertEqual(tailscale.identity("127.0.0.1", h)[:2], ("tailnet", "owner@example.com"))
        self.assertEqual(tailscale.identity("::1", h)[:2], ("tailnet", "owner@example.com"))
        self.assertEqual(tailscale.identity("127.0.0.1", {"Host": "localhost:8150"})[0], "local")

    def test_anon_needs_password(self):
        class S(dict):
            def update(self, x):
                dict.update(self, x)
        s = S(password_hash="", owner_login="o@example.com", access_mode="tailnet", allowlist=[], others_can_edit=False)
        self.assertIsNone(tailscale.role(s, ("anon", None, "")))
        self.assertEqual(tailscale.role(s, ("anon", None, ""), password_ok=True), "owner")

    def test_serve_never_funnel_and_never_replaces(self):
        calls = []

        class R:
            def __init__(self, out="", code=0):
                self.stdout, self.stderr, self.returncode = out, "", code

        def fake(cmd, **kw):
            calls.append(cmd[1:])
            if cmd[1:3] == ["serve", "status"]:
                return R(json.dumps({"Web": {"example-machine.example-tailnet.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:9999"}}}}}))
            return R()
        orig = tailscale.exe
        tailscale.exe = lambda: "tailscale"
        try:
            with self.assertRaises(RuntimeError):
                tailscale.serve_on(8150, 443, run=fake)
            tailscale.serve_on(8150, 8443, run=fake)
            tailscale.serve_off(8443, run=fake)
        finally:
            tailscale.exe = orig
        self.assertFalse(any("funnel" in " ".join(c) for c in calls))
        self.assertIn(["serve", "--bg", "--https=8443", "http://127.0.0.1:8150"], calls)
        self.assertIn(["serve", "--https=8443", "off"], calls)
        self.assertFalse(any("reset" in c for c in calls))


if __name__ == "__main__":
    unittest.main()
