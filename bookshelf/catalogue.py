# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""The catalogue: every book, fic and audiobook, in one SQLite file (<data dir>/catalogue.sqlite).

Each row keeps the record as JSON, so a new field needs no migration. Edits keep their history (before and after of
each changed field), and any edit can be undone, newest first. The finished-reading state and the audiobook player's
place are kept here too.

Mirrors the dashboard's calibre_books.py (catalog / info / compact): `compact()` returns the same short keys the
shelf script (static/books3d.js) draws from.
"""
import datetime
import json
import sqlite3
import threading
import unicodedata
import re

# The editable fields and their kinds. "list" fields are lists of strings.
FIELDS = {
    "title": "str", "authors": "list", "series": "str", "series_index": "float", "description": "text",
    "tags": "list", "publisher": "str", "pubdate": "str", "isbn": "str", "language": "str",
    # fan fiction (AO3 and the like); empty for other books
    "fandoms": "list", "relationships": "list", "characters": "list", "additional_tags": "list",
    "rating": "str", "warnings": "list", "categories": "list", "words": "int", "chapters": "str",
    "status": "str", "updated": "str", "work_id": "str", "work_url": "str",
}
FIC_FIELDS = ["fandoms", "relationships", "characters", "additional_tags", "rating", "warnings", "categories",
              "words", "chapters", "status", "updated", "work_id", "work_url"]


def now():
    return datetime.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def today():
    return datetime.date.today().isoformat()


def norm(s):
    """Folded for comparing: accents and case gone, punctuation to spaces, a leading article dropped."""
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(c)).lower()
    s = s.replace("&", " and ").replace("'", "")
    s = " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())
    return re.sub(r"^(the|a|an) ", "", s)


def clean_value(field, v):
    kind = FIELDS[field]
    if kind == "list":
        if isinstance(v, str):
            v = v.split("\n") if "\n" in v else v.split(",") if field != "authors" else re.split(r"[,&;]| and ", v)
        out, seen = [], set()
        for x in v or []:
            x = " ".join(str(x).split())[:300]
            if x and x.lower() not in seen:
                seen.add(x.lower())
                out.append(x)
        return out[:200]
    if kind == "float":
        if v in (None, ""):
            return None
        try:
            f = float(v)
        except (TypeError, ValueError):
            raise ValueError("%s must be a number" % field)
        return int(f) if f == int(f) else f
    if kind == "int":
        if v in (None, ""):
            return None
        try:
            return int(str(v).replace(",", ""))
        except ValueError:
            raise ValueError("%s must be a whole number" % field)
    if kind == "text":
        return str(v or "")[:20000].strip()
    return " ".join(str(v or "").split())[:500]


def empty(v):
    return v in (None, "", [], 0)


class Catalogue:
    def __init__(self, path):
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.lock = threading.RLock()
        with self.lock, self.db:
            self.db.executescript("""
              create table if not exists books (id integer primary key, rec text not null);
              create table if not exists edits (id integer primary key, book integer, at text, before text,
                                                after text, undone integer default 0);
              create table if not exists places (book integer primary key, place text);
            """)

    # ---- records ----
    def add(self, rec):
        rec = dict(rec)
        rec.setdefault("added", now())
        for f in FIELDS:
            rec[f] = clean_value(f, rec.get(f)) if f in rec else ([] if FIELDS[f] == "list" else None if FIELDS[f] in ("float", "int") else "")
        rec["title"] = rec["title"] or "Untitled"
        with self.lock, self.db:
            cur = self.db.execute("insert into books (rec) values (?)", (json.dumps(rec),))
            rec["id"] = cur.lastrowid
            self.db.execute("update books set rec = ? where id = ?", (json.dumps(rec), rec["id"]))
        return rec

    def get(self, bid):
        with self.lock:
            r = self.db.execute("select rec from books where id = ?", (int(bid),)).fetchone()
        return json.loads(r[0]) if r else None

    def all(self):
        with self.lock:
            return [json.loads(r[0]) for r in self.db.execute("select rec from books order by id")]

    def _put(self, rec):
        self.db.execute("update books set rec = ? where id = ?", (json.dumps(rec), rec["id"]))

    def set_raw(self, bid, **kw):
        """Fields that aren't edits (files, cover, calibre id): no history."""
        with self.lock, self.db:
            rec = self.get(bid)
            rec.update(kw)
            self._put(rec)
        return rec

    def delete(self, bid):
        with self.lock, self.db:
            self.db.execute("delete from books where id = ?", (int(bid),))
            self.db.execute("delete from places where book = ?", (int(bid),))

    # ---- edits, with history and undo ----
    def edit(self, bid, changes, only_empty=False):
        """Apply {field: value}. only_empty: leave fields that already have a value. Returns (record, changed)."""
        with self.lock, self.db:
            rec = self.get(bid)
            if not rec:
                raise KeyError(bid)
            before, after = {}, {}
            for f, v in changes.items():
                if f == "cover":           # a cover swap is recorded so it can be undone too
                    if rec.get("cover") != v:
                        before[f], after[f] = rec.get("cover"), v
                    continue
                if f not in FIELDS:
                    continue
                v = clean_value(f, v)
                if only_empty and not empty(rec.get(f)):
                    continue
                if rec.get(f) != v:
                    before[f], after[f] = rec.get(f), v
            if not after:
                return rec, {}
            if "title" in after and not after["title"]:
                raise ValueError("A book needs a title")
            rec.update(after)
            self._put(rec)
            self.db.execute("insert into edits (book, at, before, after) values (?, ?, ?, ?)",
                            (rec["id"], now(), json.dumps(before), json.dumps(after)))
            return rec, after

    def history(self, bid):
        with self.lock:
            rows = self.db.execute("select id, at, before, after, undone from edits where book = ? order by id desc",
                                   (int(bid),)).fetchall()
        return [{"id": i, "at": at, "before": json.loads(b), "after": json.loads(a), "undone": bool(u)}
                for i, at, b, a, u in rows]

    def undo(self, bid):
        """Undo the newest edit not yet undone. Returns (record, the fields put back) or (record, {})."""
        with self.lock, self.db:
            r = self.db.execute("select id, before from edits where book = ? and undone = 0 order by id desc limit 1",
                                (int(bid),)).fetchone()
            rec = self.get(bid)
            if not r:
                return rec, {}
            before = json.loads(r[1])
            rec.update(before)
            self._put(rec)
            self.db.execute("update edits set undone = 1 where id = ?", (r[0],))
            return rec, before

    # ---- finished reading ----
    def set_finished(self, bid, finished, when=None):
        with self.lock, self.db:
            rec = self.get(bid)
            if not rec:
                raise KeyError(bid)
            rec["finished_at"] = (when or today()) if finished else ""
            self._put(rec)
            return rec

    # ---- the player's (and reader's) place ----
    def place(self, bid):
        with self.lock:
            r = self.db.execute("select place from places where book = ?", (int(bid),)).fetchone()
        return json.loads(r[0]) if r else None

    def set_place(self, bid, place):
        with self.lock, self.db:
            self.db.execute("insert or replace into places (book, place) values (?, ?)", (int(bid), json.dumps(place)))

    # ---- finding duplicates ----
    def find_dup(self, file_name=None, title=None, authors=None, work_id=None):
        """The record an incoming book duplicates, and why: (record, reason) or (None, "").
        Order: the AO3 work id, then the file name, then title + author."""
        books = self.all()
        if work_id:
            for b in books:
                if str(b.get("work_id") or "") == str(work_id):
                    return b, "same AO3 work id (%s)" % work_id
        if file_name:
            low = file_name.lower()
            for b in books:
                if any((f.get("orig") or "").lower() == low for f in b.get("files", [])):
                    return b, "same file name"
        if title:
            t = norm(title)
            a = {norm(x) for x in (authors or []) if x}
            for b in books:
                if norm(b.get("title")) == t and (not a or a & {norm(x) for x in b.get("authors", [])}):
                    return b, "same title and author"
        return None, ""


def kind_of(rec):
    if rec.get("kind") == "audio":
        return "audio"
    return "fic" if rec.get("work_id") or rec.get("fandoms") else "book"


def compact(rec):
    """The short form the shelf draws (the same keys as the dashboard's calibre_books.compact)."""
    fmts = sorted({(f.get("fmt") or "").upper() for f in rec.get("files", []) if f.get("fmt")})
    c = {"k": "b%d" % rec["id"], "id": rec["id"], "t": rec.get("title") or "", "a": rec.get("authors") or [],
         "s": rec.get("series") or "", "si": rec.get("series_index"), "g": rec.get("tags") or [],
         "d": rec.get("pubdate") or "", "ad": (rec.get("added") or "")[:10], "f": fmts,
         "cv": bool(rec.get("cover")), "cu": "/books/cover?id=%d&v=%s" % (rec["id"], rec.get("cover") or "") if rec.get("cover") else "",
         "kind": kind_of(rec), "fin": rec.get("finished_at") or "", "lang": rec.get("language") or "",
         "pub": rec.get("publisher") or ""}
    if rec.get("kind") == "audio":
        c["h"] = round((rec.get("duration") or 0) / 3600, 1)
        c["p"] = int(max(120, min(1100, (rec.get("duration") or 0) / 60)))   # length as pages, for thickness
    elif rec.get("words"):
        c["p"] = int(rec["words"] / 300)
    if c["kind"] == "fic":
        c["fic"] = {"fd": rec.get("fandoms") or [], "rel": rec.get("relationships") or [],
                    "rt": rec.get("rating") or "", "st": rec.get("status") or "", "w": rec.get("words") or 0,
                    "chs": rec.get("chapters") or "", "wid": rec.get("work_id") or ""}
    return c
