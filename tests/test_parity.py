# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""The parts mirrored from the full setup: the Bookshelf, marks, reports, each person's places, the shelves' data,
cover colours, read aloud (not installed), the batch clean-ups."""
import http.client
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from bookshelf import cleanup, covers
from bookshelf.library_state import person_of
from bookshelf.server import App, serve_in_thread
from tests import helpers as H


class Parity(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bs-par-"))
        self.app = App(self.tmp / "data")
        self.srv, self.port = serve_in_thread(self.app)
        self.csrf = "0123456789abcdef0123456789abcdef"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.app.cat.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": "localhost:%d" % self.port, "Cookie": "bs_csrf=%s" % self.csrf}
        if method == "POST":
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

    def add(self, name, data):
        st, body, _ = self.req("POST", "/books/upload", data, {"X-Filename": name, "Content-Type": "application/octet-stream"})
        self.assertEqual(st, 200, body)
        return max(b["id"] for b in self.app.cat.all())

    def test_shelves_data_uses_the_shared_keys(self):
        bid = self.add("a.epub", H.epub())
        aid = self.add("l.m4b", H.m4b())
        _, body, _ = self.req("GET", "/books/data")
        d = json.loads(body)
        b = d["books"][0]
        self.assertEqual(b["k"], "c%d" % bid)
        for key in ("t", "a", "s", "si", "g", "d", "f", "cv", "fin"):
            self.assertIn(key, b)
        self.assertEqual(set(d), {"books", "on", "marked", "reported", "finished"})
        _, body, _ = self.req("GET", "/audio/data")
        a = json.loads(body)["books"][0]
        self.assertEqual((a["k"], a["af"], a["an"]), ("a:lib:%d" % aid, "lib", aid))
        # the audiobook's player in the shelf's frame, with a Close
        st, page, _ = self.req("GET", "/audio/listen?f=lib&n=%d" % aid)
        self.assertEqual(st, 200)
        self.assertIn(b"pclose", page)
        # descriptions are searched on the server, and shown escaped
        _, body, _ = self.req("GET", "/books/descsearch?q=short+description")
        self.assertEqual(json.loads(body), ["c%d" % bid])
        _, body, _ = self.req("GET", "/books/info?id=%d" % bid)
        i = json.loads(body)
        self.assertEqual(i["comments"], "<p>A short description.</p>")
        self.assertEqual(i["files"][0]["fmt"], "EPUB")
        self.assertEqual(i["ids"], {"isbn": "9780000000002"})

    def test_bookshelf_add_reorder_remove(self):
        a = self.add("a.epub", H.epub(title="One"))
        b = self.add("b.epub", H.epub(title="Two"))
        for k in ("c%d" % a, "c%d" % b):
            self.assertEqual(self.req("POST", "/books/shelf", {"op": "add", "k": k})[0], 200)
        self.req("POST", "/books/shelf", {"op": "layout", "shelves": {"added": ["c%d" % b, "c%d" % a]}})
        _, body, _ = self.req("GET", "/books/shelfdata")
        sh = json.loads(body)["shelves"][0]
        self.assertEqual([x["k"] for x in sh["books"]], ["c%d" % b, "c%d" % a])
        self.req("POST", "/books/shelf", {"op": "remove", "k": "c%d" % b})
        _, body, _ = self.req("GET", "/books/shelfdata")
        self.assertEqual([x["k"] for x in json.loads(body)["shelves"][0]["books"]], ["c%d" % a])
        self.assertEqual(self.req("POST", "/books/shelf", {"op": "add", "k": "../x"})[0], 400)
        _, body, _ = self.req("GET", "/books/data")
        self.assertEqual(json.loads(body)["on"], ["c%d" % a])

    def test_marks_and_reports(self):
        bid = self.add("a.epub", H.epub())
        _, body, _ = self.req("POST", "/books/mark", {"id": bid, "on": True})
        self.assertEqual(json.loads(body)["marked"], [bid])
        self.assertTrue(self.app.cat.get(bid))   # marking deletes nothing
        st, body, _ = self.req("POST", "/books/report", {"id": bid, "kind": "mismatch", "text": "wrong author"})
        r = json.loads(body)[0]
        self.assertEqual((r["kind"], r["text"], r["by"]), ("mismatch", "wrong author", "Owner"))
        self.assertEqual(self.req("POST", "/books/report", {"id": bid})[0], 400)   # say what's wrong
        _, body, _ = self.req("GET", "/books/data")
        self.assertEqual(json.loads(body)["reported"], [bid])
        _, body, _ = self.req("POST", "/books/report", {"id": bid, "resolve": r["n"]})
        self.assertEqual(json.loads(body), [])
        _, body, _ = self.req("GET", "/books/data")
        self.assertEqual(json.loads(body)["reported"], [])

    def test_each_person_keeps_their_own_place(self):
        bid = self.add("a.epub", H.epub())
        st = self.app.state
        st.place_set("owner", bid, "read", {"cfi": "a", "fraction": 0.2})
        st.place_set("friend@example.com", bid, "read", {"cfi": "b", "fraction": 0.7})
        st.place_set("owner", bid, "voice", {"cfi": "c", "fraction": 0.3, "voice": "af_heart", "speed": 9})
        self.assertEqual(st.place("owner", bid)["cfi"], "a")
        self.assertEqual(st.place("friend@example.com", bid)["fraction"], 0.7)
        self.assertEqual(st.place("owner", bid, "voice")["speed"], 1.8)
        self.assertEqual(person_of(("tailnet", "Friend@Example.com")), ("friend@example.com", "Friend"))
        self.assertEqual(person_of(("local", None))[0], "owner")
        # audiobooks: a reader's place is theirs; only the owner's ending marks the book finished
        aid = self.add("l.m4b", H.m4b())
        from bookshelf import audiobooks
        audiobooks.save_place(self.app.cat, aid, {"part": 0, "t": 99, "ended": True}, st, "friend@example.com")
        self.assertFalse(self.app.cat.get(aid).get("finished_at"))
        self.assertEqual(audiobooks.place_for(self.app.cat, aid, st, "friend@example.com")["t"], 99)
        self.assertIsNone(audiobooks.place_for(self.app.cat, aid, st, "owner"))
        _, body, _ = self.req("POST", "/audio/place", {"id": aid, "part": 0, "t": 5, "ended": True})
        self.assertTrue(json.loads(body)["finished"])

    def test_voice_not_installed(self):
        bid = self.add("a.epub", H.epub())
        self.assertTrue(self.app.voice.why_off())
        self.assertEqual(self.app.voice.voices(), [])
        st, body, _ = self.req("POST", "/books/voice", {"text": "Hello.", "voice": "af_heart"})
        self.assertEqual(st, 503)
        self.assertIn(b"isn't installed", body)
        self.app.settings.update({"voice_python": str(self.tmp / "nope.exe"), "voice_models": str(self.tmp)})
        self.assertIn("wasn't found", self.app.voice.why_off())

    def test_cover_colours_when_pillow_is_there(self):
        if not covers.available():
            self.skipTest("Pillow isn't installed (it's optional)")
        from PIL import Image
        p = self.tmp / "c.png"
        Image.new("RGB", (60, 90), (200, 30, 40)).save(p)
        cv = covers.Covers(self.tmp / "data")
        out = cv.thumb(7, p)
        self.assertTrue(out.is_file())
        c = cv.colours()["7"]
        self.assertEqual(c["c"], "#c81e28")
        self.assertLess(c["l"], 0.5)
        self.assertAlmostEqual(c["a"], 0.667, places=2)

    def test_spine_pictures_only_from_the_spines_folder(self):
        bid = self.add("a.epub", H.epub())
        (self.tmp / "data" / "spines").mkdir(parents=True)
        (self.tmp / "data" / "spines" / ("%d.png" % bid)).write_bytes(H.PNG)
        _, body, _ = self.req("GET", "/books/data")
        self.assertEqual(json.loads(body)["books"][0]["sp"], str(bid))
        self.assertEqual(self.req("GET", "/books/spineimg?f=%d" % bid)[0], 200)
        self.assertEqual(self.req("GET", "/books/spineimg?f=..%2Fsettings")[0], 404)

    def test_edit_cover_from_the_page_and_undo(self):
        import base64
        bid = self.add("a.epub", H.epub(cover=False))
        k = "c%d" % bid
        url = "data:image/png;base64," + base64.b64encode(H.PNG).decode()
        st, body, _ = self.req("POST", "/books/coverset", {"k": k, "data": url})
        self.assertEqual(st, 200, body)
        self.assertTrue(self.app.cat.get(bid).get("cover"))
        self.req("POST", "/books/undo", {"k": k})
        self.assertFalse(self.app.cat.get(bid).get("cover"))
        self.assertEqual(self.req("POST", "/books/coverset", {"k": k, "data": "data:text/html;base64,PGI+"})[0], 400)
        # look-up settings from the editor
        _, body, _ = self.req("POST", "/books/settings", {"ao3_enabled": True})
        self.assertEqual(json.loads(body), {"openlibrary_enabled": False, "ao3_enabled": True})

    def test_dupcheck_by_file_name(self):
        self.add("a.epub", H.epub())
        _, body, _ = self.req("POST", "/books/dupcheck", {"names": ["a.epub", "new.epub"]})
        d = json.loads(body)
        self.assertIn("same file name", d["a.epub"])
        self.assertEqual(d["new.epub"], "")


class Cleanup(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bs-clean-"))
        self.app = App(self.tmp / "data")

    def tearDown(self):
        self.app.cat.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_names(self):
        self.assertEqual(cleanup.fix_authors(["Weir| Andy"]), ["Andy Weir"])
        self.assertEqual(cleanup.fix_authors(["Weir, Andy"]), ["Andy Weir"])
        self.assertEqual(cleanup.fix_authors(["Andrew Dobson| Robert D. Holt"]), ["Andrew Dobson", "Robert D. Holt"])
        self.assertEqual(cleanup.fix_authors(["Fay| Jim| Funk| David"]), ["Jim Fay", "David Funk"])
        self.assertEqual(cleanup.fix_authors(["A Person; edited by: B Person"]), ["A Person", "B Person"])
        self.assertEqual(cleanup.fix_title("Weir, Andy - Project Hail Mary", ["Andy Weir"]), "Project Hail Mary")
        self.assertTrue(cleanup.mismatch("The Lighthouse Ledger", "Cooking With Gas"))
        self.assertFalse(cleanup.mismatch("The Lighthouse Ledger", "Lighthouse Ledger (Retail)"))

    def _add(self, title, author, name):
        st = self.app.importer.receive(__import__("io").BytesIO(H.epub(title=title, author=author)), len(H.epub(title=title, author=author)), name, "")
        return self.app.importer.ingest(st, name)

    def test_metadata_dry_run_then_apply_and_undo(self):
        r = self._add("Weir, Ada - Real Title", "Weir, Ada", "x.epub")
        p = cleanup.plan_metadata(self.app)
        self.assertEqual(self.app.cat.get(r["id"])["authors"], ["Weir, Ada"])   # a dry run changes nothing
        names = [x for x in p["names"] if x["id"] == r["id"]]
        self.assertEqual((names[0]["title"], names[0]["authors"]), ("Real Title", ["Ada Weir"]))
        cleanup.apply_metadata(self.app, p)
        self.assertEqual(self.app.cat.get(r["id"])["title"], "Real Title")
        self.assertTrue(list((self.tmp / "data" / "backups").glob("catalogue-*.sqlite")))
        self.app.cat.undo(r["id"])
        self.assertEqual(self.app.cat.get(r["id"])["title"], "Weir, Ada - Real Title")

    def test_duplicates(self):
        a = self._add("The Same Book", "Ada Example", "one.epub")
        b = self._add("Same Book (Retail)", "Ada Example", "two.epub")
        c = self._add("Other Book", "Bo Other", "three.epub")   # (the test files share one ISBN: same ISBN + author = copies)
        g = cleanup.plan_duplicates(self.app)
        self.assertEqual(len(g), 1)
        self.assertEqual(sorted([g[0]["keep"]] + g[0]["drop"]), sorted([a["id"], b["id"]]))
        self.assertTrue(self.app.cat.get(b["id"]))   # dry run
        cleanup.apply_duplicates(self.app, g)
        left = {x["id"] for x in self.app.cat.all()}
        self.assertIn(c["id"], left)
        self.assertEqual(len(left & {a["id"], b["id"]}), 1)
        self.assertTrue(any((self.tmp / "data" / "trash").iterdir()))

    def test_report_batch_and_fix(self):
        r = self._add("Wrong", "Ada Example", "w.epub")
        self.app.state.report_add(("owner", "Owner"), r["id"], "title is wrong", "mismatch")
        batch = cleanup.open_reports_batch(self.app)
        self.assertEqual(batch[0]["reports"], [{"kind": "Mismatched metadata", "text": "title is wrong"}])
        batch[0]["set"] = {"title": "Right", "not_a_field": 1}
        done, failed = cleanup.apply_report_fixes(self.app, batch)
        self.assertEqual((done, failed), ([r["id"]], {}))
        self.assertEqual(self.app.cat.get(r["id"])["title"], "Right")
        self.assertEqual(len(self.app.state.open_reports()), 1)   # reports stay open until resolved


    def test_folder_import_copies_and_shelves(self):
        from bookshelf import folder_import
        src = self.tmp / "drive"
        (src / "Sci-fi" / "Two Parts").mkdir(parents=True)
        (src / "Sci-fi" / "Two Parts" / "01.mp3").write_bytes(H.mp3(title="Part One", artist="Bo Other", album="Two Parts"))
        (src / "Sci-fi" / "Two Parts" / "02.mp3").write_bytes(H.mp3(title="Part Two", artist="Bo Other", album="Two Parts"))
        (src / "Classics").mkdir()
        (src / "Classics" / "whole.m4b").write_bytes(H.m4b())
        (src / "Classics" / "book.epub").write_bytes(H.epub(title="Folder Book"))
        kinds = sorted((k, sh, len(p)) for k, sh, p, _ in folder_import.plan(src))
        self.assertEqual(kinds, [("audio", "Classics", 1), ("audio", "Sci-fi", 2), ("book", "Classics", 1)])
        added, skipped = folder_import.run(self.app, src, say=lambda *a: None)
        self.assertEqual((added, skipped), (3, 0))
        self.assertTrue((src / "Sci-fi" / "Two Parts" / "01.mp3").is_file())   # the originals stay
        aud = [b for b in self.app.cat.all() if b.get("kind") == "audio"]
        self.assertEqual(sorted(b["collection"] for b in aud), ["Classics", "Sci-fi"])
        self.assertEqual(max(len(b["files"]) for b in aud), 2)
        self.assertEqual(folder_import.run(self.app, src, say=lambda *a: None), (0, 3))   # duplicates skipped


if __name__ == "__main__":
    unittest.main()
