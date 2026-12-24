# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""Batch clean-ups of the whole library, always a dry run first (mirrors the full setup's book_metadata.py,
book_dedupe.py and book_report_fix.py; see PARITY.md).

    python -m bookshelf.cleanup metadata   [--apply] [--online]   names, wrong books, missing details
    python -m bookshelf.cleanup duplicates [--apply]              extra copies to the data folder's trash/
    python -m bookshelf.cleanup reports                           the open issue reports, as a JSON batch to fill in
    python -m bookshelf.cleanup report-fix BATCH.json [--apply]   apply researched fixes for reported books
    (each takes --data DIR, else BOOKSHELF_DATA, else ./data)

Without --apply nothing changes: each writes what it would do to <data>/reports/<name>.md. With --apply the
catalogue is first copied to <data>/backups/, and every change to a book is an ordinary edit, so each can also be
undone one at a time from the book (Edit, Undo last edit). Reports stay open; resolve them on the book when they
look right.

metadata, three passes:
  1. Broken names (offline). "Weir, Andy" and "Weir| Andy" become "Andy Weir"; "A; B" become two authors; a leading
     "edited by:" goes; a title that starts with its own author ("Weir, Andy - Project Hail Mary") loses that.
  2. Wrong book (offline). Each EPUB's own title is compared with the record's. Where they share almost no words the
     record describes some other book: it takes the file's title and authors. A file whose own title is junk (a DOI,
     "Microsoft Word - ...") is listed instead.
  3. Missing details (online, only with --online and Open Library look-ups on in Settings). Books with no tags, no
     description or no cover are looked up; only empty fields are filled; title and authors are never changed here.

duplicates: two books are copies when a file is byte-for-byte the same, or the title (folded: case, accents,
punctuation, a leading The/A/An, "(Retail)", "[epub]", a trailing ": A Novel") and first author match, or the ISBN and
first author match. Never when both are in a series with different numbers, or in different languages. The best copy
is kept (an EPUB, more formats, a cover, a description, more tags, a series, the oldest); a format it lacks is moved
over from the copy first; the copy's folder goes to <data>/trash/ and its record is removed.

report-fix: a JSON list of {id, set: {field: value}, cover: path or URL-free file, notes}, as research produced.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

from . import catalogue
from .book_import import safe_join
from .book_metadata import epub_meta

JUNK = re.compile(r"^(doi:|microsoft word|untitled|unknown|title$|book$|ebook$|[0-9a-f]{8}-[0-9a-f]{4}-)|^B0[0-9A-Z]{8}\b|"
                  r"\.(docx?|pdf|indd|rtf|txt)$", re.I)
STOP = {"of", "and", "the", "a", "an", "to", "in", "s", "on", "for", "with", "novel", "book"}
CRED = re.compile(r"^(phd|md|jr\.?|sr\.?|dr\.?|ph\.d\.?)$", re.I)
PARTICLE = re.compile(r"^(van|von|de|da|di|du|le|la|del|der|den|st\.?)\s", re.I)


def fold(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def title_key(t):
    t = fold(t)
    t = re.sub(r"\([^)0-9]*\)|\[[^\]0-9]*\]", " ", t)
    t = re.sub(r"[:\-–—]\s*(a|an)\s+(novel|memoir|thriller|romance|novella)\s*$", "", t)
    t = re.sub(r"&", " and ", t)
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return re.sub(r"^(the|a|an) ", "", t)


def surname(name):
    w = re.findall(r"[a-z]+", fold(name))
    return w[-1] if w else ""


# ---- pass 1: names ----
def fix_authors(names, known=()):
    out = []
    for name in names or []:
        for piece in [re.sub(r"^(editors?|edited by|ed\.|translated by|translator):\s*", "", p.strip(), flags=re.I)
                      for p in name.split(";") if p.strip()]:
            if "|" not in piece and piece.count(",") == 1 and not re.search(r",\s*(jr|sr)\.?$", piece, re.I):
                piece = piece.replace(",", "|")          # "Weir, Andy"
            if "|" not in piece:
                out.append(piece)
                continue
            parts = [x.strip() for x in piece.split("|") if x.strip()]
            parts = [x for x in parts if not CRED.match(x)] or parts[:1]
            if len(parts) == 1:
                out.append(parts[0])
            elif len(parts) % 2 == 0 and all(len(parts[i].split()) == 1 or PARTICLE.match(parts[i]) for i in range(0, len(parts), 2)):
                for i in range(0, len(parts), 2):          # surname, given, surname, given...
                    a, b = "%s %s" % (parts[i + 1], parts[i]), "%s %s" % (parts[i], parts[i + 1])
                    out.append(b if b.lower() in known and a.lower() not in known else a)
            else:
                out.extend(parts)                          # full names in a row
    seen, clean = set(), []
    for a in out:
        a = re.sub(r"\s+", " ", a).strip(" ,")
        if a and a.lower() not in seen:
            seen.add(a.lower())
            clean.append(a)
    return clean


def fix_title(title, authors):
    m = re.match(r"\s*([^-:]+?),\s*([^-:]+?)\s+-\s+(.+)$", title or "")
    if m and authors and ({surname(m.group(1)), surname(m.group(2))} & {surname(a) for a in authors}):
        t = m.group(3).strip()
        s = re.match(r"(.+?)\s+\d{1,3}\s*-\s*(.+)$", t)
        return s.group(2).strip() if s else t
    return title


# ---- pass 2: does the record describe the file? ----
def words(t):
    return set(title_key(t).split()) - STOP


def mismatch(record, inside):
    a, b = words(record), words(inside)
    if not a or not b:
        return False
    common = len(a & b)
    return max(common / len(a), common / len(b)) < 0.34


def _epub(settings, rec):
    for f in rec.get("files") or []:
        if (f.get("fmt") or "").lower() == "epub" and not f.get("external"):
            try:
                p = safe_join(settings.library_dir, f["path"])
            except Exception:
                return None
            return p if p.is_file() else None
    return None


def plan_metadata(app):
    books = [b for b in app.cat.all() if b.get("kind") != "audio"]
    known = {a.lower() for b in books for a in b.get("authors") or [] if "|" not in a and ";" not in a and "," not in a}
    names, wrong, junk = [], [], []
    for b in books:
        authors = fix_authors(b.get("authors"), known)
        title = fix_title(b.get("title") or "", authors)
        if authors != (b.get("authors") or []) or title != (b.get("title") or ""):
            names.append({"id": b["id"], "old": [b.get("title"), b.get("authors")], "title": title, "authors": authors})
        p = _epub(app.settings, b)
        if p:
            m = epub_meta(p)
            it, ia = m.get("title") or "", m.get("authors") or []
            author_words = set().union(*(words(a) for a in authors)) if authors else set()
            if it and mismatch(title, it) and not words(it) <= author_words:
                if JUNK.search(it.strip()):
                    junk.append({"id": b["id"], "title": title, "inside": it})
                else:
                    ia = fix_authors(ia, known) or authors
                    wrong.append({"id": b["id"], "old": [title, authors], "title": fix_title(it, ia), "authors": ia})
    wrong_ids = {w["id"] for w in wrong}
    fetch = sorted(wrong_ids | {b["id"] for b in books if not (b.get("tags") and b.get("description") and b.get("cover"))})
    return {"names": names, "wrong": wrong, "junk": junk, "fetch": fetch}


def apply_metadata(app, plan, online=False, say=print):
    backup(app)
    n = 0
    for x in plan["names"] + plan["wrong"]:
        app.cat.edit(x["id"], {"title": x["title"], "authors": x["authors"]})
        n += 1
    filled = 0
    if online:
        if not app.settings["openlibrary_enabled"]:
            raise SystemExit("Turn Open Library look-ups on in Settings first.")
        from .book_metadata import fetch_cover, openlibrary_lookup
        for bid in plan["fetch"]:
            b = app.cat.get(bid)
            try:
                got = openlibrary_lookup(b.get("title", ""), b.get("authors"), b.get("isbn", ""))
            except Exception as e:
                say("  ! #%d %s" % (bid, type(e).__name__))
                continue
            fields = {k: v for k, v in got.items() if k in ("description", "tags", "publisher", "pubdate", "isbn", "language")}
            if fields:
                _, ch = app.cat.edit(bid, fields, only_empty=True)
                filled += bool(ch)
            if got.get("cover_url") and not b.get("cover"):
                try:
                    data, _ = fetch_cover(got["cover_url"])
                    app.importer.set_cover(bid, data)
                except Exception:
                    pass
    return n, filled


# ---- duplicates ----
def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _score(b):
    fm = {(f.get("fmt") or "").lower() for f in b.get("files") or []}
    return ("epub" in fm, len(fm), bool(b.get("cover")), bool(b.get("description")), len(b.get("tags") or []),
            bool(b.get("series")), -b["id"])


def plan_duplicates(app):
    books = [b for b in app.cat.all() if b.get("kind") != "audio"]
    parent = {b["id"]: b["id"] for b in books}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def never(a, b):
        if a.get("series") and b.get("series") and a.get("series_index") not in (None, b.get("series_index")) \
                and b.get("series_index") is not None:
            return True
        return bool(a.get("language") and b.get("language") and a["language"][:2] != b["language"][:2])

    def join(ids):
        ids = list(ids)
        for x in ids[1:]:
            a, b = app.cat.get(ids[0]), app.cat.get(x)
            if not never(a, b):
                parent[find(x)] = find(ids[0])

    by = defaultdict(list)
    for b in books:
        first = surname((b.get("authors") or [""])[0])
        t = title_key(b.get("title"))
        if t and t not in ("unknown", "untitled", "book", "ebook"):
            by[("t", t, first)].append(b["id"])
        if b.get("isbn"):
            by[("i", re.sub(r"[^0-9xX]", "", b["isbn"]), first)].append(b["id"])
        for f in b.get("files") or []:
            if f.get("external"):
                continue
            try:
                p = safe_join(app.settings.library_dir, f["path"])
                if p.is_file():
                    by[("f", (f.get("fmt") or "").lower(), p.stat().st_size, _sha(p))].append(b["id"])
            except Exception:
                pass
    for ids in by.values():
        if len(set(ids)) > 1:
            join(sorted(set(ids)))
    groups = defaultdict(list)
    for b in books:
        groups[find(b["id"])].append(b)
    out = []
    for g in groups.values():
        if len(g) > 1:
            g.sort(key=_score, reverse=True)
            out.append({"keep": g[0]["id"], "drop": [b["id"] for b in g[1:]],
                        "titles": ["%s / %s" % (b.get("title"), ", ".join(b.get("authors") or [])) for b in g]})
    return out


def apply_duplicates(app, groups):
    backup(app)
    trash = app.settings.data_dir / "trash"
    lib = app.settings.library_dir
    for g in groups:
        keep = app.cat.get(g["keep"])
        for bid in g["drop"]:
            b = app.cat.get(bid)
            have = {(f.get("fmt") or "").lower() for f in keep.get("files") or []}
            moved = [f for f in b.get("files") or [] if (f.get("fmt") or "").lower() not in have and not f.get("external")]
            if moved:   # a format the keeper lacks: give it to the keeper first
                kd = safe_join(lib, keep.get("dir") or "")
                for f in moved:
                    src = safe_join(lib, f["path"])
                    dst = kd / src.name
                    if src.is_file() and not dst.exists():
                        shutil.copy2(src, dst)
                        keep["files"].append(dict(f, path=dst.relative_to(lib).as_posix()))
                app.cat.set_raw(keep["id"], files=keep["files"])
            if b.get("dir"):
                src = safe_join(lib, b["dir"])
                if src.is_dir() and src != lib:
                    dst = trash / ("%s-%d" % (datetime.datetime.now().strftime("%Y%m%d-%H%M%S"), bid))
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(src), str(dst))
            app.cat.delete(bid)


# ---- reported books ----
def open_reports_batch(app):
    """The open reports as a batch to research: one entry per book, its reports and its record."""
    by = defaultdict(list)
    for r in app.state.open_reports():
        by[r["id"]].append(r)
    out = []
    for bid, rs in by.items():
        b = app.cat.get(bid) or {}
        out.append({"id": bid, "reports": [{"kind": r["kind_label"], "text": r["text"]} for r in rs],
                    "now": {f: b.get(f) for f in ("title", "authors", "series", "series_index", "tags", "description",
                                                  "publisher", "pubdate", "isbn", "language")},
                    "set": {}, "cover": "", "notes": ""})
    return out


def apply_report_fixes(app, batch):
    backup(app)
    done, failed = [], {}
    for x in batch:
        try:
            fields = {k: v for k, v in (x.get("set") or {}).items() if k in catalogue.FIELDS}
            if fields:
                app.cat.edit(int(x["id"]), fields)
            c = x.get("cover")
            if c and Path(c).is_file():
                app.importer.set_cover(int(x["id"]), Path(c).read_bytes())
            done.append(x["id"])
        except Exception as e:
            failed[x["id"]] = str(e)[:200]
    return done, failed


# ---- shared ----
def backup(app):
    d = app.settings.data_dir / "backups"
    d.mkdir(parents=True, exist_ok=True)
    src = app.settings.data_dir / "catalogue.sqlite"
    dst = d / ("catalogue-%s.sqlite" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    with app.cat.lock:
        import sqlite3
        out = sqlite3.connect(str(dst))
        app.cat.db.backup(out)
        out.close()
    return dst


def report(app, name, lines):
    d = app.settings.data_dir / "reports"
    d.mkdir(parents=True, exist_ok=True)
    p = d / (name + ".md")
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bookshelf.cleanup", description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=["metadata", "duplicates", "reports", "report-fix"])
    ap.add_argument("batch", nargs="?")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--online", action="store_true")
    ap.add_argument("--data", default=os.environ.get("BOOKSHELF_DATA") or "data")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    from .server import App
    app = App(Path(a.data))
    today = datetime.date.today().isoformat()
    if a.what == "metadata":
        p = plan_metadata(app)
        L = ["# Metadata fixes, %s%s" % (today, "" if a.apply else " (dry run)"), ""]
        L += ["## Names (%d)" % len(p["names"])] + ["- #%d %s / %s -> %s / %s" % (x["id"], x["old"][0], ", ".join(x["old"][1] or []),
                                                                             x["title"], ", ".join(x["authors"])) for x in p["names"]]
        L += ["", "## Wrong book (%d)" % len(p["wrong"])] + ["- #%d %s -> %s / %s" % (x["id"], x["old"][0], x["title"], ", ".join(x["authors"]))
                                                            for x in p["wrong"]]
        L += ["", "## File title is junk: check by hand (%d)" % len(p["junk"])] + ["- #%d %s (file says %r)" % (x["id"], x["title"], x["inside"]) for x in p["junk"]]
        L += ["", "## Missing details to look up (%d)" % len(p["fetch"]), "%s" % (" ".join("#%d" % i for i in p["fetch"]) or "none")]
        if a.apply:
            n, filled = apply_metadata(app, p, a.online)
            L += ["", "Applied: %d names and titles; %d books filled in online." % (n, filled)]
        print("Report:", report(app, "Metadata-Fixes", L))
    elif a.what == "duplicates":
        g = plan_duplicates(app)
        L = ["# Duplicates, %s%s" % (today, "" if a.apply else " (dry run)"), "", "%d groups." % len(g), ""]
        for x in g:
            L.append("- keep #%d, drop %s: %s" % (x["keep"], ", ".join("#%d" % i for i in x["drop"]), " | ".join(x["titles"])))
        if a.apply:
            apply_duplicates(app, g)
            L += ["", "Applied: the extra copies are in the data folder's trash/."]
        print("Report:", report(app, "Duplicates", L))
    elif a.what == "reports":
        p = app.settings.data_dir / "reports" / ("report-batch-%s.json" % today)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(open_reports_batch(app), ensure_ascii=False, indent=1), encoding="utf-8")
        print("Batch to fill in:", p)
    else:
        if not a.batch:
            raise SystemExit("Name the batch file: python -m bookshelf.cleanup report-fix BATCH.json")
        batch = json.loads(Path(a.batch).read_text(encoding="utf-8"))
        L = ["# Report fixes, %s%s" % (today, "" if a.apply else " (dry run)"), ""]
        for x in batch:
            L.append("- #%s: %s%s" % (x["id"], ", ".join(sorted((x.get("set") or {}).keys())) or "no fields",
                                      "; new cover" if x.get("cover") else ""))
        if a.apply:
            done, failed = apply_report_fixes(app, batch)
            L += ["", "%d written, %d failed." % (len(done), len(failed))] + ["- #%s failed: %s" % kv for kv in failed.items()]
        print("Report:", report(app, "Report-Fixes", L))


if __name__ == "__main__":
    main()
