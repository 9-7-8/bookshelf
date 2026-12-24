# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""Calibre, optional. With it turned on in Settings and `calibredb` found, uploads are also added to the Calibre
library, edits are written there with `calibredb set_metadata`, and Settings can import an existing Calibre library
(its files stay where Calibre keeps them). With it off, the template's own folder and catalogue do everything.

Calibre's desktop app must be closed while calibredb writes. Mirrors the dashboard's calibre_books.py (which reads
metadata.db directly) and book_import.py (which runs calibredb add).
"""
import json
import shutil
import subprocess
from pathlib import Path

FIELD_MAP = {"title": "title", "authors": "authors", "series": "series", "series_index": "series_index",
             "description": "comments", "tags": "tags", "publisher": "publisher", "pubdate": "pubdate",
             "language": "languages"}


class Calibre:
    def __init__(self, settings, run=subprocess.run):
        self.settings = settings
        self.run = run

    def exe(self):
        p = self.settings["calibredb_path"]
        if p and Path(p).is_file():
            return p
        return shutil.which("calibredb") or ""

    def enabled(self):
        return bool(self.settings["calibre_enabled"] and self.settings["calibre_library"] and self.exe())

    def _db(self, *args, timeout=180):
        cmd = [self.exe()] + list(args) + ["--with-library", self.settings["calibre_library"]]
        r = self.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout or "calibredb failed").strip()[-500:])
        return r.stdout

    def add(self, path):
        """Add one file; Calibre's id for it, or None when Calibre called it a duplicate."""
        out = self._db("add", str(path))   # calibredb skips a title+author it already has
        for line in out.splitlines():
            if "book ids:" in line.lower():
                ids = [x.strip() for x in line.split(":", 1)[1].split(",") if x.strip().isdigit()]
                if ids:
                    return int(ids[0])
        return None

    def set_metadata(self, cid, fields):
        args = []
        for k, v in fields.items():
            if k == "isbn":
                args += ["--field", "identifiers:isbn:%s" % v]
                continue
            if k not in FIELD_MAP:
                continue
            if isinstance(v, list):
                v = (" & " if k == "authors" else ",").join(v)
            args += ["--field", "%s:%s" % (FIELD_MAP[k], "" if v is None else v)]
        if args:
            self._db("set_metadata", str(int(cid)), *args)

    def listing(self):
        out = self._db("list", "--for-machine", "--fields",
                       "title,authors,series,series_index,tags,publisher,pubdate,identifiers,languages,comments,formats,cover")
        return json.loads(out or "[]")
