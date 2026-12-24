# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""Uploads into the library: name cleaning, the duplicate check, reading each file's metadata and cover, and filing
it in the library folder as <Author>/<Title> (<id>)/.

Duplicates are skipped and said so, checked in this order: the AO3 work id, the file name, then title + author.
Uploaded files are only ever stored and parsed, never run. Mirrors the dashboard's book_import.py (save_upload,
dup_of, run).
"""
import os
import re
import secrets
import shutil
import zipfile
from pathlib import Path

from . import audiobook_meta, book_metadata

BOOK_EXTS = {"epub", "pdf", "mobi", "azw3", "html"}
AUDIO_EXTS = {"m4b", "m4a", "mp3"}
RESERVED = {"con", "prn", "aux", "nul"} | {"com%d" % i for i in range(1, 10)} | {"lpt%d" % i for i in range(1, 10)}
MAX_ZIP_FILES = 2000


class Refused(Exception):
    """An upload not taken. .status is the HTTP status to answer with."""

    def __init__(self, msg, status=400, dup=None):
        super().__init__(msg)
        self.status, self.dup = status, dup


def safe_name(name, fallback="file"):
    """A plain file name: no folders, no '..', no characters Windows or POSIX refuse, no reserved device names."""
    name = str(name or "").replace("\\", "/").split("/")[-1]
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip(" .")
    stem, dot, ext = name.rpartition(".")
    if not stem:
        stem, ext, dot = ext, "", ""
    if stem.lower() in RESERVED:
        stem = "_" + stem
    name = (stem[:150] + dot + ext[:10]) if stem else ""
    return name or fallback


def safe_join(root, *parts):
    """root/parts, refusing anything that would land outside root (.., absolute paths, links out)."""
    root = Path(root).resolve()
    p = root.joinpath(*[str(x) for x in parts]).resolve()
    if p != root and root not in p.parents:
        raise Refused("Path outside the library", 400)
    return p


def ext_of(name):
    return Path(name).suffix.lower().lstrip(".")


def check_type(name, allowed):
    e = ext_of(name)
    if e == "htm":
        e = "html"
    if e not in allowed:
        raise Refused("%s files aren't allowed (Settings > Upload types)" % (e or "Extensionless"), 415)
    return e


class Importer:
    def __init__(self, settings, cat, calibre=None):
        self.settings, self.cat, self.calibre = settings, cat, calibre

    @property
    def staging(self):
        p = self.settings.data_dir / "staging"
        p.mkdir(exist_ok=True)
        return p

    # ---- receiving ----
    def receive(self, stream, length, name, group=""):
        """Stream one upload to staging. Returns the staged path. Caps the size; never trusts the name."""
        name = safe_name(name)
        check_type(name, set(self.settings["allowed_types"]))
        cap = int(self.settings["max_upload_mb"]) * 1024 * 1024
        if length > cap:
            raise Refused("Over the %d MB limit (Settings > Maximum upload size)" % self.settings["max_upload_mb"], 413)
        if group:
            if not re.match(r"^[a-f0-9]{8,64}$", group):
                raise Refused("Bad group id")
            d = safe_join(self.staging, group)
            d.mkdir(exist_ok=True)
            dest = safe_join(d, name)
        else:
            dest = safe_join(self.staging, secrets.token_hex(8) + "-" + name)
        got = 0
        with open(dest, "wb") as f:
            while got < length:
                chunk = stream.read(min(1 << 20, length - got))
                if not chunk:
                    break
                got += len(chunk)
                f.write(chunk)
        if not got:
            dest.unlink()
            raise Refused("Empty file")
        return dest

    # ---- filing ----
    def ingest(self, staged, orig_name):
        """One staged file (book, audiobook file, or a zip of audio parts) into the catalogue."""
        try:
            e = ext_of(orig_name)
            if e == "zip":
                return self._ingest_zip(staged, orig_name)
            if e in AUDIO_EXTS:
                return self._ingest_audio([staged], [orig_name], Path(orig_name).stem)
            return self._ingest_book(staged, orig_name)
        finally:
            if staged.exists():
                staged.unlink()

    def finish_group(self, group, name):
        """An uploaded folder of audio parts, as one audiobook."""
        if not re.match(r"^[a-f0-9]{8,64}$", group or ""):
            raise Refused("Bad group id")
        d = safe_join(self.staging, group)
        if not d.is_dir():
            raise Refused("Nothing uploaded for that group", 404)
        try:
            parts = sorted((p for p in d.iterdir() if ext_of(p.name) in AUDIO_EXTS), key=lambda p: _natural(p.name))
            if not parts:
                raise Refused("No audio files in that folder")
            return self._ingest_audio(parts, [p.name for p in parts], safe_name(name, "Audiobook"))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def _dup(self, name, meta):
        b, why = self.cat.find_dup(file_name=name, title=meta.get("title"), authors=meta.get("authors"),
                                   work_id=meta.get("work_id"))
        if b:
            raise Refused("Skipped %s: already in the library as \"%s\" (%s)" % (name, b.get("title"), why), 409,
                          dup={"id": b["id"], "title": b.get("title"), "why": why})

    def _book_dir(self, rec):
        author = safe_name((rec.get("authors") or ["Unknown"])[0], "Unknown")[:60]
        title = safe_name(rec.get("title") or "Untitled", "Untitled")[:80]
        d = safe_join(self.settings.library_dir, author, "%s (%d)" % (title, rec["id"]))
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _file(self, rec, d, src, orig, move=True):
        name = safe_name(orig)
        dest = safe_join(d, name)
        n = 1
        while dest.exists():
            dest = safe_join(d, "%s (%d)%s" % (Path(name).stem, n, Path(name).suffix))
            n += 1
        (shutil.move if move else shutil.copy2)(str(src), str(dest))
        rel = dest.relative_to(self.settings.library_dir).as_posix()
        return {"path": rel, "orig": orig, "size": dest.stat().st_size, "fmt": ext_of(name)}

    def _cover(self, d, cover):
        if not cover:
            return ""
        data, ext = cover
        p = safe_join(d, "cover.%s" % ext)
        p.write_bytes(data)
        return p.relative_to(self.settings.library_dir).as_posix()

    def _ingest_book(self, staged, orig):
        meta = book_metadata.read_file(staged)
        meta.setdefault("title", "")
        if not meta["title"]:
            meta["title"] = re.sub(r"[_]+", " ", Path(orig).stem)
        self._dup(orig, meta)
        cover = meta.pop("_cover", None)
        rec = self.cat.add(dict(meta, kind="book", files=[]))
        d = self._book_dir(rec)
        f = self._file(rec, d, staged, orig)
        rec = self.cat.set_raw(rec["id"], files=[f], cover=self._cover(d, cover), dir=d.relative_to(self.settings.library_dir).as_posix())
        self._to_calibre(rec)
        return rec

    def _ingest_audio(self, parts, names, fallback_title):
        meta = audiobook_meta.read_audio(parts[0])
        total = 0.0
        for p in parts:
            total += (audiobook_meta.read_audio(p) if p is not parts[0] else meta).get("duration", 0) or 0
        meta.setdefault("title", fallback_title)
        self._dup(names[0], meta)
        cover = meta.pop("_cover", None)
        narrator = meta.pop("narrator", "")
        meta.pop("duration", None)
        rec = self.cat.add(dict(meta, kind="audio", files=[], duration=total, narrator=narrator))
        d = self._book_dir(rec)
        files = [self._file(rec, d, p, n) for p, n in zip(parts, names)]
        return self.cat.set_raw(rec["id"], files=files, cover=self._cover(d, cover), dir=d.relative_to(self.settings.library_dir).as_posix())

    def _ingest_zip(self, staged, orig):
        """A zip of audio parts (one audiobook). Only audio and pictures are taken out; nothing else is opened."""
        try:
            z = zipfile.ZipFile(staged)
        except zipfile.BadZipFile:
            raise Refused("Not a readable zip")
        cap = int(self.settings["max_upload_mb"]) * 1024 * 1024
        with z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            if len(infos) > MAX_ZIP_FILES:
                raise Refused("Too many files in the zip")
            if sum(i.file_size for i in infos) > cap * 2:
                raise Refused("The zip unpacks to more than twice the upload limit", 413)
            audio = sorted((i for i in infos if ext_of(i.filename) in AUDIO_EXTS), key=lambda i: _natural(i.filename))
            if not audio:
                raise Refused("No audio files in the zip (zips are for audiobooks in parts)")
            work = safe_join(self.staging, "zip-" + secrets.token_hex(8))
            work.mkdir()
            try:
                parts, names = [], []
                for i, info in enumerate(audio):
                    nm = safe_name(info.filename, "part%03d.mp3" % i)
                    dest = safe_join(work, "%04d-%s" % (i, nm))
                    with z.open(info) as src, open(dest, "wb") as out:
                        shutil.copyfileobj(src, out, 1 << 20)
                    parts.append(dest)
                    names.append(nm)
                return self._ingest_audio(parts, names, Path(safe_name(orig)).stem)
            finally:
                shutil.rmtree(work, ignore_errors=True)

    def _to_calibre(self, rec):
        if not (self.calibre and self.calibre.enabled()):
            return
        try:
            cid = self.calibre.add(safe_join(self.settings.library_dir, rec["files"][0]["path"]))
            if cid:
                self.cat.set_raw(rec["id"], calibre_id=cid)
        except Exception as e:   # Calibre trouble never loses the upload
            self.cat.set_raw(rec["id"], calibre_error=str(e)[:300])

    # ---- covers ----
    def set_cover(self, bid, data):
        ext = book_metadata.image_ext(data)
        if not ext:
            raise Refused("Covers must be JPEG, PNG, WebP or GIF", 415)
        if len(data) > 20 * 1024 * 1024:
            raise Refused("Cover over 20 MB", 413)
        rec = self.cat.get(bid)
        d = safe_join(self.settings.library_dir, rec.get("dir") or "")
        if d == self.settings.library_dir:
            d = self._book_dir(rec)
            self.cat.set_raw(bid, dir=d.relative_to(self.settings.library_dir).as_posix())
        n = len(list(d.glob("cover*")))
        p = safe_join(d, "cover-%d.%s" % (n + 1, ext))   # the old cover stays, so undo can put it back
        p.write_bytes(data)
        return self.cat.edit(bid, {"cover": p.relative_to(self.settings.library_dir).as_posix()})

    # ---- an existing Calibre library ----
    def import_calibre(self):
        if not (self.calibre and self.calibre.enabled()):
            raise Refused("Calibre isn't turned on, or calibredb wasn't found")
        added = skipped = 0
        for c in self.calibre.listing():
            fmts = c.get("formats") or []
            name = Path(fmts[0]).name if fmts else ""
            b, _ = self.cat.find_dup(file_name=name, title=c.get("title"), authors=_authors(c.get("authors")))
            if b:
                skipped += 1
                continue
            ids = c.get("identifiers") or {}
            rec = self.cat.add({"kind": "book", "title": c.get("title", ""), "authors": _authors(c.get("authors")),
                                "series": c.get("series") or "", "series_index": c.get("series_index") if c.get("series") else None,
                                "tags": c.get("tags") or [], "publisher": c.get("publisher") or "",
                                "pubdate": (c.get("pubdate") or "")[:10], "isbn": ids.get("isbn", ""),
                                "language": ",".join(c.get("languages") or []),
                                "description": book_metadata._strip_html(c.get("comments") or ""),
                                "calibre_id": c.get("id"), "files": []})
            files = [{"path": p, "orig": Path(p).name, "size": _size(p), "fmt": ext_of(p), "external": True} for p in fmts]
            self.cat.set_raw(rec["id"], files=files, cover_external=c.get("cover") or "")
            added += 1
        return {"added": added, "skipped": skipped}


def _authors(a):
    if isinstance(a, list):
        return a
    return [x.strip() for x in str(a or "").split("&") if x.strip()]


def _size(p):
    try:
        return os.path.getsize(p)
    except OSError:
        return 0


def _natural(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]
