# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""What people do with the books, beside the catalogue: the curated Bookshelf, marks for deletion, issue reports and
each person's reading places. Mirrors the full setup's bookshelf.py (shelf / shelf_set / mark_set), book_reports.py
and library_people.py; see PARITY.md. Everything lives in the catalogue's SQLite file.

A person is who the request comes from: their Tailscale login when it comes through `tailscale serve`, else "owner"
(this computer, or the password). Each person keeps their own places, so two readers of one book don't collide.
"""
import json
import re

from .catalogue import now

ADDED = "added"
KEY = re.compile(r"^(c\d+|a:[\w-]{1,40}:\d+)$")
# the four kinds of issue a reader can report, plus an optional line of text
KINDS = {"cover": "Bad/missing cover", "missing": "Missing metadata", "mismatch": "Mismatched metadata", "other": "Other"}


def person_of(ident):
    """(key, name) for the person asking: a Tailscale login, or "owner" for this computer and the password."""
    kind, login = (ident or (None, None))[:2]
    if kind == "tailnet" and login:
        return login.lower(), login.split("@")[0]
    return "owner", "Owner"


class State:
    def __init__(self, cat):
        self.cat, self.db, self.lock = cat, cat.db, cat.lock
        with self.lock, self.db:
            self.db.executescript("""
              create table if not exists kv (k text primary key, v text);
              create table if not exists marks (book integer primary key, at text);
              create table if not exists reports (n integer primary key, book integer, kind text, text text,
                                                  by text, login text, at text, resolved text);
              create table if not exists people (person text, book integer, what text, data text,
                                                 primary key (person, book, what));
            """)

    def _get(self, k, default):
        r = self.db.execute("select v from kv where k = ?", (k,)).fetchone()
        return json.loads(r[0]) if r else default

    def _set(self, k, v):
        self.db.execute("insert or replace into kv (k, v) values (?, ?)", (k, json.dumps(v)))

    # ---- the Bookshelf: only the books you add, in your order (drag to reorder) ----
    def shelf_state(self):
        with self.lock:
            s = self._get("bookshelf", {})
        s.setdefault("added", [])
        s.setdefault("shelves", {})
        return s

    def shelf(self, books_by_key):
        """[{"key", "name", "garden", "books"}]: one shelf, "My Bookshelf", the added books in their saved order."""
        s = self.shelf_state()
        items = [k for k in s["added"] if k in books_by_key]
        order = [k for k in s["shelves"].get(ADDED, []) if k in items]
        order += [k for k in items if k not in order]
        return [{"key": ADDED, "name": "My Bookshelf", "garden": False, "books": [books_by_key[k] for k in order]}]

    def shelf_set(self, data):
        """{"op": "add"|"remove", "k"} or {"op": "layout", "shelves": {shelf key: [keys]}}."""
        op = data.get("op")
        with self.lock, self.db:
            s = self.shelf_state()
            if op in ("add", "remove"):
                k = str(data.get("k", ""))
                if not KEY.match(k):
                    raise ValueError("bad key")
                if op == "add" and k not in s["added"]:
                    s["added"].append(k)
                if op == "remove":
                    s["added"] = [x for x in s["added"] if x != k]
                    for v in s["shelves"].values():
                        while k in v:
                            v.remove(k)
            elif op == "layout":
                sh = data.get("shelves")
                if not isinstance(sh, dict):
                    raise ValueError("shelves")
                clean = {}
                for key, keys in sh.items():
                    if not (isinstance(key, str) and re.fullmatch(r"[\w-]{1,40}", key) and isinstance(keys, list)):
                        raise ValueError("shelf")
                    clean[key] = [str(k) for k in keys if KEY.match(str(k))][:20000]
                s["shelves"] = clean
            else:
                raise ValueError("op")
            s["updated"] = now()
            self._set("bookshelf", s)
        return {"ok": True}

    def on_shelf(self):
        return set(self.shelf_state()["added"])

    # ---- marked for deletion: a list, nothing is deleted ----
    def marks(self):
        with self.lock:
            return sorted(r[0] for r in self.db.execute("select book from marks"))

    def mark_set(self, bid, on):
        bid = int(bid)
        if not self.cat.get(bid):
            raise ValueError("no such book")
        with self.lock, self.db:
            if on:
                self.db.execute("insert or replace into marks (book, at) values (?, ?)", (bid, now()))
            else:
                self.db.execute("delete from marks where book = ?", (bid,))
        return {"ok": True, "marked": self.marks()}

    # ---- issue reports ----
    def reports_for(self, bid):
        with self.lock:
            rows = self.db.execute("select n, kind, text, by, at from reports where book = ? and resolved is null order by n",
                                   (int(bid),)).fetchall()
        return [{"n": n, "kind": k, "text": t, "by": b, "at": a} for n, k, t, b, a in rows]

    def reported_ids(self):
        with self.lock:
            return sorted(r[0] for r in self.db.execute("select distinct book from reports where resolved is null"))

    def report_add(self, person, bid, text, kind=None):
        text = " ".join(str(text or "").split())[:1000]
        kind = kind if kind in KINDS else None
        rec = self.cat.get(bid) if str(bid).isdigit() else None
        if not rec or not (text or kind):
            raise ValueError("Which book, and what's wrong?")
        with self.lock, self.db:
            self.db.execute("insert into reports (book, kind, text, by, login, at) values (?, ?, ?, ?, ?, ?)",
                            (rec["id"], kind, text, person[1], person[0], now()))
        return self.reports_for(rec["id"])

    def report_resolve(self, bid, n):
        with self.lock, self.db:
            self.db.execute("update reports set resolved = ? where n = ? and book = ?", (now(), int(n), int(bid)))
        return self.reports_for(bid)

    def open_reports(self):
        """Every open report, for the batch fixer (tools/report_fix.py)."""
        with self.lock:
            rows = self.db.execute("select n, book, kind, text, by, at from reports where resolved is null order by book, n").fetchall()
        return [{"n": n, "id": b, "kind": k, "kind_label": KINDS.get(k or "", ""), "text": t, "by": by, "at": at}
                for n, b, k, t, by, at in rows]

    # ---- each person's places: "read" (the page), "voice" (where read-aloud paused), "listen" (audiobooks) ----
    def place(self, person, bid, what="read"):
        with self.lock:
            r = self.db.execute("select data from people where person = ? and book = ? and what = ?",
                                (person, int(bid), what)).fetchone()
        return json.loads(r[0]) if r else None

    def place_set(self, person, bid, what, data):
        bid = int(bid)
        if not self.cat.get(bid):
            raise ValueError("no such book")
        f = lambda v: round(max(0.0, min(1.0, float(v or 0))), 4)
        d = {"cfi": str(data.get("cfi") or "")[:500], "fraction": f(data.get("fraction")),
             "chapter": str(data.get("chapter") or "")[:200], "at": now()}
        if what == "voice":
            d["voice"] = str(data.get("voice") or "")[:40]
            d["speed"] = round(max(0.6, min(1.8, float(data.get("speed") or 1))), 2)
        with self.lock, self.db:
            self.db.execute("insert or replace into people (person, book, what, data) values (?, ?, ?, ?)",
                            (person, bid, what, json.dumps(d)))
        return d
