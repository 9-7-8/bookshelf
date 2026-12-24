#!/usr/bin/env python3
# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""Optional: put a few public-domain books in the library to try it with.

    python fetch_samples.py [--data DIR] [--no-audio]

Downloads four Project Gutenberg EPUBs (the no-images editions, so they carry no cover art: the shelf draws plain
covers of its own) into ./samples/ (not tracked by git), adds them to the library, and, if ffmpeg is installed,
makes a 20-second tone as a sample audiobook. These are the only requests it makes, to gutenberg.org.
"""
import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from bookshelf.book_import import Refused
from bookshelf.server import App

HERE = Path(__file__).resolve().parent
BOOKS = [(11, "Alice's Adventures in Wonderland"), (84, "Frankenstein"), (1342, "Pride and Prejudice"),
         (1661, "The Adventures of Sherlock Holmes")]
UA = "bookshelf-template/0.1 (fetching four public-domain sample books)"


def fetch(gid, dest):
    if dest.exists() and dest.stat().st_size > 10000:
        return dest
    url = "https://www.gutenberg.org/ebooks/%d.epub.noimages" % gid
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        dest.write_bytes(r.read(30 * 1024 * 1024))
    time.sleep(2)   # be gentle with a volunteer-run site
    return dest


def add(app, path, name):
    data = path.read_bytes()
    try:
        staged = app.importer.receive(io.BytesIO(data), len(data), name)
        rec = app.importer.ingest(staged, name)
        if rec.get("cover"):   # samples use the shelf's own plain covers, never a file's cover art
            (app.settings.library_dir / rec["cover"]).unlink()
            app.cat.set_raw(rec["id"], cover="")
        print("  added: %s" % rec["title"])
    except Refused as e:
        print("  %s" % e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.environ.get("BOOKSHELF_DATA") or str(HERE / "data"))
    ap.add_argument("--no-audio", action="store_true")
    a = ap.parse_args()
    app = App(a.data)
    out = HERE / "samples"
    out.mkdir(exist_ok=True)
    for gid, title in BOOKS:
        print("Fetching %s..." % title)
        try:
            p = fetch(gid, out / ("pg%d.epub" % gid))
        except OSError as e:
            print("  couldn't fetch it: %s" % e)
            continue
        add(app, p, "pg%d.epub" % gid)
    if not a.no_audio and shutil.which("ffmpeg"):
        p = out / "sample-tone.m4b"
        if not p.exists():
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=20",
                            "-c:a", "aac", "-b:a", "64k", "-metadata", "title=Sample Tone Audiobook",
                            "-metadata", "artist=Bookshelf Template", "-metadata", "album=Sample Tone Audiobook",
                            "-metadata", "genre=Sample", str(p)], check=True)
        add(app, p, "sample-tone.m4b")
    elif not a.no_audio:
        print("ffmpeg not found: no sample audiobook (anything else still works).")
    print("Done. Start the library with: python app.py")


if __name__ == "__main__":
    sys.exit(main())
