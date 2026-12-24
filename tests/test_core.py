# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""Upload parsing, duplicates, edits and undo, finished, filters, AO3 parsing, path safety, settings."""
import io
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from bookshelf import ao3, audiobook_meta, book_metadata, filters, settings as settings_mod
from bookshelf.book_import import Importer, Refused, safe_join, safe_name
from bookshelf.catalogue import Catalogue, compact
from bookshelf.settings import Settings
from tests import helpers as H


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bs-test-"))
        self.s = Settings(self.tmp / "data")
        self.cat = Catalogue(self.s.data_dir / "catalogue.sqlite")
        self.imp = Importer(self.s, self.cat)

    def tearDown(self):
        self.cat.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def upload(self, name, data, group=""):
        staged = self.imp.receive(io.BytesIO(data), len(data), name, group)
        return staged if group else self.imp.ingest(staged, name)


class TestParsing(Base):
    def test_epub_metadata_and_cover(self):
        r = self.upload("a test book.epub", H.epub(series="Test Saga", index="2"))
        self.assertEqual(r["title"], "A Test Book")
        self.assertEqual(r["authors"], ["Ada Example"])
        self.assertEqual(r["series"], "Test Saga")
        self.assertEqual(r["series_index"], 2)
        self.assertEqual(r["isbn"], "9780000000002")
        self.assertEqual(r["publisher"], "Example Press")
        self.assertEqual(r["pubdate"], "1901-02-03")
        self.assertEqual(r["description"], "A short description.")
        self.assertTrue(r["cover"].endswith("cover.png"))
        self.assertTrue((self.s.library_dir / r["files"][0]["path"]).is_file())

    def test_mp3_tags(self):
        r = self.upload("listen.mp3", H.mp3(album="Book of Tests"))
        self.assertEqual(r["kind"], "audio")
        self.assertEqual(r["title"], "Book of Tests")
        self.assertEqual(r["authors"], ["Ada Example"])
        self.assertTrue(r["cover"])
        self.assertGreater(r["duration"], 0)

    def test_m4b_tags(self):
        r = self.upload("listen.m4b", H.m4b())
        self.assertEqual(r["title"], "Sample Listen")
        self.assertEqual(r["series"], "Example Saga")
        self.assertEqual(r["series_index"], 2)
        self.assertAlmostEqual(r["duration"], 3600, delta=1)
        self.assertTrue(r["cover"])

    def test_zip_of_parts_is_one_audiobook(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("Book/02.mp3", H.mp3(album="Zipped Book"))
            z.writestr("Book/01.mp3", H.mp3(album="Zipped Book"))
            z.writestr("../../evil.txt", "nope")
        r = self.upload("zipped.zip", b.getvalue())
        self.assertEqual([f["orig"] for f in r["files"]], ["01.mp3", "02.mp3"])
        self.assertFalse((self.tmp / "evil.txt").exists())

    def test_folder_group(self):
        gid = "ab" * 8
        self.upload("01.mp3", H.mp3(album="Folder Book"), gid)
        self.upload("02.mp3", H.mp3(album="Folder Book"), gid)
        r = self.imp.finish_group(gid, "Folder Book")
        self.assertEqual(len(r["files"]), 2)

    def test_disallowed_type_and_size(self):
        with self.assertRaises(Refused) as e:
            self.upload("run.exe", b"MZ")
        self.assertEqual(e.exception.status, 415)
        self.s.update({"max_upload_mb": 1})
        with self.assertRaises(Refused) as e:
            self.imp.receive(io.BytesIO(b""), 2 * 1024 * 1024, "big.epub")
        self.assertEqual(e.exception.status, 413)


class TestDuplicates(Base):
    def test_same_file_name(self):
        self.upload("Book One.epub", H.epub(title="Book One"))
        with self.assertRaises(Refused) as e:
            self.upload("Book One.epub", H.epub(title="Something Else"))
        self.assertEqual(e.exception.status, 409)
        self.assertEqual(e.exception.dup["why"], "same file name")

    def test_same_title_and_author(self):
        self.upload("first.epub", H.epub(title="The Same Book"))
        with self.assertRaises(Refused) as e:
            self.upload("second copy.epub", H.epub(title="Same Book"))   # the article is ignored
        self.assertEqual(e.exception.dup["why"], "same title and author")

    def test_other_author_is_not_a_dup(self):
        self.upload("first.epub", H.epub(title="Common Title", author="Ada Example"))
        r = self.upload("second.epub", H.epub(title="Common Title", author="Bo Other"))
        self.assertEqual(r["authors"], ["Bo Other"])

    def test_ao3_work_id_first(self):
        self.upload("ledger.epub", H.ao3_epub())
        other = H.ao3_epub(title="Renamed")
        with self.assertRaises(Refused) as e:
            self.upload("renamed.epub", other)
        self.assertIn("AO3 work id", e.exception.dup["why"])


class TestEdits(Base):
    def test_edit_and_undo(self):
        r = self.upload("b.epub", H.epub())
        r2, changed = self.cat.edit(r["id"], {"title": "New Title", "tags": "a, b", "series_index": "3"})
        self.assertEqual(changed, {"title": "New Title", "tags": ["a", "b"], "series_index": 3})
        self.cat.edit(r["id"], {"publisher": "Other House"})
        self.assertEqual(len(self.cat.history(r["id"])), 2)
        back, restored = self.cat.undo(r["id"])
        self.assertEqual(back["publisher"], "Example Press")
        back, restored = self.cat.undo(r["id"])
        self.assertEqual(back["title"], "A Test Book")
        self.assertEqual(back["tags"], ["Testing"])
        self.assertEqual(self.cat.undo(r["id"])[1], {})
        self.assertTrue(all(h["undone"] for h in self.cat.history(r["id"])))

    def test_only_empty(self):
        r = self.upload("b.epub", H.epub())
        _, changed = self.cat.edit(r["id"], {"title": "Ignored", "language": "fr", "series": "Filled"}, only_empty=True)
        self.assertEqual(set(changed), {"series"})

    def test_bad_values(self):
        r = self.upload("b.epub", H.epub())
        with self.assertRaises(ValueError):
            self.cat.edit(r["id"], {"series_index": "two"})
        with self.assertRaises(ValueError):
            self.cat.edit(r["id"], {"title": ""})

    def test_cover_replace_and_undo(self):
        r = self.upload("b.epub", H.epub())
        old = r["cover"]
        rec, _ = self.imp.set_cover(r["id"], H.PNG)
        self.assertNotEqual(rec["cover"], old)
        self.assertEqual(self.cat.undo(r["id"])[0]["cover"], old)
        with self.assertRaises(Refused):
            self.imp.set_cover(r["id"], b"<svg onload=alert(1)>")


class TestFinished(Base):
    def test_toggle(self):
        r = self.upload("b.epub", H.epub())
        self.assertTrue(self.cat.set_finished(r["id"], True, "2024-05-06")["finished_at"] == "2024-05-06")
        self.assertEqual(compact(self.cat.get(r["id"]))["fin"], "2024-05-06")
        self.assertEqual(self.cat.set_finished(r["id"], False)["finished_at"], "")

    def test_audiobook_end_marks_finished(self):
        from bookshelf import audiobooks
        r = self.upload("listen.m4b", H.m4b())
        place, rec = audiobooks.save_place(self.cat, r["id"], {"part": 0, "t": 100})
        self.assertFalse(rec.get("finished_at"))
        place, rec = audiobooks.save_place(self.cat, r["id"], {"part": 0, "t": 3600, "ended": True})
        self.assertTrue(rec["finished_at"])
        self.assertTrue(self.cat.place(r["id"])["done"])
        self.assertEqual(self.cat.set_finished(r["id"], False)["finished_at"], "")   # can be unmarked


class TestFilters(Base):
    def setUp(self):
        super().setUp()
        self.a = self.upload("a.epub", H.epub(title="Alpha", series="Saga", index="1"))
        self.b = self.upload("b.epub", H.epub(title="Beta", series="Saga", index="2"))
        self.c = self.upload("ledger.epub", H.ao3_epub())
        self.d = self.upload("listen.m4b", H.m4b())
        self.cat.set_finished(self.b["id"], True, "2024-01-01")
        self.cat.set_finished(self.d["id"], True, "2024-02-02")
        self.cat.set_finished(self.c["id"], True, "2023-12-12")

    def ids(self, out):
        return sorted(b["id"] for b in out.get("books", []) + out.get("finished", []))

    def test_finished_shelf_newest_first(self):
        out = filters.view(self.cat.all(), "shelf", {})
        self.assertEqual([b["id"] for b in out["finished"]], [self.d["id"], self.b["id"], self.c["id"]])
        self.assertEqual([b["id"] for b in out["books"]], [self.a["id"]])

    def test_hide_finished_in_every_view(self):
        for v in filters.VIEWS:
            out = filters.view(self.cat.all(), v, {"hide_finished": True})
            if v == "series":
                shown = [b for s in out["series"] for b in s["books"]]
            else:
                shown = out["books"] + out["finished"]
                self.assertEqual(out["finished"], [], v)
            self.assertTrue(all(not b["fin"] for b in shown), v)
        self.assertEqual(self.ids(filters.view(self.cat.all(), "audio", {})), [self.d["id"]])
        self.assertEqual(self.ids(filters.view(self.cat.all(), "audio", {"hide_finished": True})), [])
        self.assertEqual(self.ids(filters.view(self.cat.all(), "fics", {})), [self.c["id"]])
        self.assertEqual(self.ids(filters.view(self.cat.all(), "fics", {"hide_finished": True})), [])
        self.assertEqual(self.ids(filters.view(self.cat.all(), "search", {"q": "alpha beta"})), [])
        self.assertEqual(self.ids(filters.view(self.cat.all(), "search", {"q": "saga"})), [self.a["id"], self.b["id"], self.d["id"]])
        self.assertEqual(self.ids(filters.view(self.cat.all(), "search", {"q": "saga", "hide_finished": True})), [self.a["id"]])
        ser = filters.view(self.cat.all(), "series", {"hide_finished": True})["series"]
        self.assertEqual([[b["id"] for b in s["books"]] for s in ser if s["name"] == "Saga"], [[self.a["id"]]])

    def test_hide_sequels(self):
        out = filters.view(self.cat.all(), "list", {"hide_sequels": True})
        self.assertNotIn(self.b["id"], self.ids(out))   # Saga #2
        self.assertNotIn(self.c["id"], self.ids(out))   # Tidewatch part 2

    def test_fic_filters(self):
        f = lambda **o: self.ids(filters.view(self.cat.all(), "shelf", o))
        self.assertEqual(f(fandom="example fandom (invented)"), [self.c["id"]])
        self.assertEqual(f(rating="Teen And Up Audiences"), [self.c["id"]])
        self.assertEqual(f(status="Work in progress"), [self.c["id"]])
        self.assertEqual(f(relationship="Keeper Ash/Sailor Bram"), [self.c["id"]])
        self.assertEqual(f(rating="Explicit"), [])

    def test_shelf_shows_setting(self):
        out = filters.view(self.cat.all(), "shelf", {}, shows="audio")
        self.assertEqual(self.ids(out), [self.d["id"]])


class TestAO3(Base):
    def test_preface_fixture(self):
        got = ao3.parse_preface((H.FIX / "ao3_preface.html").read_text(encoding="utf-8"))
        self.assertEqual(got["work_id"], "99999901")
        self.assertEqual(got["title"], "The Lighthouse Ledger")
        self.assertEqual(got["authors"], ["quillpseud (inkwell_example)", "orphan_account"])
        self.assertEqual(got["rating"], "Teen And Up Audiences")
        self.assertEqual(got["warnings"], ["No Archive Warnings Apply"])
        self.assertEqual(got["categories"], ["F/M", "Gen"])
        self.assertEqual(got["fandoms"], ["Example Fandom (Invented)"])
        self.assertEqual(got["relationships"], ["Keeper Ash/Sailor Bram"])
        self.assertEqual(got["characters"], ["Keeper Ash", "Sailor Bram", "The Gull"])
        self.assertEqual(got["additional_tags"], ["Slow Burn", "Found Family"])
        self.assertEqual(got["language"], "English")
        self.assertEqual((got["series"], got["series_index"]), ("Tidewatch", 2))
        self.assertEqual((got["pubdate"], got["updated"], got["words"], got["chapters"]), ("2021-03-04", "2021-06-30", 12345, "3/?"))
        self.assertEqual(got["status"], "Work in progress")
        self.assertEqual(got["description"], "A placeholder summary for testing.\nSecond line.")

    def test_epub_upload_gets_fic_fields(self):
        r = self.upload("ledger.epub", H.ao3_epub())
        self.assertEqual(r["work_id"], "99999901")
        self.assertEqual(r["fandoms"], ["Example Fandom (Invented)"])
        self.assertEqual(compact(r)["kind"], "fic")
        self.assertEqual(compact(r)["fic"]["st"], "Work in progress")

    def test_html_download(self):
        data = (H.FIX / "ao3_preface.html").read_bytes()
        r = self.upload("ledger.html", data)
        self.assertEqual(r["title"], "The Lighthouse Ledger")
        self.assertEqual(r["words"], 12345)

    def test_work_page_and_update_check(self):
        page = (H.FIX / "ao3_work_page.html").read_text(encoding="utf-8")
        calls = []

        def fake(url):
            calls.append(url)
            if url.endswith("robots.txt"):
                return url, "User-agent: *\nDisallow: /works/*/bookmarks\n"
            return url, page
        ao3._robots.clear()
        ao3.MIN_GAP = 0
        got = ao3.lookup("https://archiveofourown.org/works/99999901", fetch=fake)
        self.assertEqual(got["chapters"], "4/?")
        self.assertEqual(got["words"], 15002)
        self.assertEqual(got["updated"], "2021-08-15")
        self.assertEqual(got["fandoms"], ["Example Fandom (Invented)"])
        res = ao3.check_update({"work_id": "99999901", "chapters": "3/?"}, fetch=fake)
        self.assertTrue(res["newer"])
        self.assertIn("4/?", res["message"])
        self.assertEqual(sum(1 for c in calls if c.endswith("robots.txt")), 1)

    def test_restricted_and_robots(self):
        ao3._robots.clear()
        ao3.MIN_GAP = 0
        fake = lambda url: (url, "User-agent: *\nDisallow: /\n") if url.endswith("robots.txt") else (url, "")
        with self.assertRaises(ao3.LookupError_):
            ao3.lookup("99999901", fetch=fake)
        ao3._robots.clear()
        fake2 = lambda url: (url, "") if url.endswith("robots.txt") else ("https://archiveofourown.org/users/login?restricted=true", "")
        self.assertTrue(ao3.lookup("99999901", fetch=fake2)["restricted"])

    def test_no_cookies_or_credentials(self):
        import urllib.request
        handlers = urllib.request.build_opener(urllib.request.HTTPRedirectHandler()).handlers
        self.assertFalse(any(isinstance(h, urllib.request.HTTPCookieProcessor) for h in handlers))
        self.assertNotIn("@", ao3.USER_AGENT)


class TestPaths(Base):
    def test_safe_name(self):
        self.assertEqual(safe_name("../../etc/passwd"), "passwd")
        self.assertEqual(safe_name("..\\..\\boot.ini"), "boot.ini")
        self.assertEqual(safe_name("CON.epub"), "_CON.epub")
        self.assertEqual(safe_name('a<b>:"c|?*.epub'), "a_b___c___.epub")
        self.assertEqual(safe_name(".."), "file")

    def test_safe_join_rejects_traversal(self):
        root = self.s.library_dir
        for bad in ("../x", "..\\x", "/etc/passwd", "a/../../x", "C:/Windows"):
            with self.assertRaises(Refused, msg=bad):
                safe_join(root, bad)
        self.assertEqual(safe_join(root, "a", "b.epub"), root / "a" / "b.epub")

    def test_upload_name_with_folders_stays_in_library(self):
        r = self.upload("../../../escape.epub", H.epub(title="Escape Attempt"))
        p = (self.s.library_dir / r["files"][0]["path"]).resolve()
        self.assertIn(self.s.library_dir, p.parents)

    def test_group_id_checked(self):
        with self.assertRaises(Refused):
            self.upload("01.mp3", H.mp3(), "../../x")


class TestSettings(Base):
    def test_kept_outside_git_and_env(self):
        self.assertTrue((self.s.data_dir / "settings.json").exists())
        env = settings_mod.env_overrides({"BOOKSHELF_SITE_TITLE": "Shelf", "BOOKSHELF_OPENLIBRARY_ENABLED": "true",
                                          "BOOKSHELF_ALLOWED_HOSTS": "a.example, b.example", "BOOKSHELF_SECRET": "x"})
        self.assertEqual(env, {"site_title": "Shelf", "openlibrary_enabled": True, "allowed_hosts": ["a.example", "b.example"]})

    def test_password(self):
        self.s.set_password("correct horse")
        self.assertTrue(self.s.check_password("correct horse"))
        self.assertFalse(self.s.check_password("wrong"))
        self.assertNotIn("correct horse", (self.s.data_dir / "settings.json").read_text())

    def test_form_cleaning(self):
        out = settings_mod.clean_form({"theme": "neon", "max_upload_mb": "-5", "allowed_types": ["epub", "exe"],
                                       "access_mode": "everyone", "tailscale_https_port": "80"}, self.s)
        self.assertEqual(out["theme"], "dark")
        self.assertEqual(out["max_upload_mb"], 1)
        self.assertEqual(out["allowed_types"], ["epub"])
        self.assertEqual(out["access_mode"], "owner")
        self.assertEqual(out["tailscale_https_port"], 443)


if __name__ == "__main__":
    unittest.main()
