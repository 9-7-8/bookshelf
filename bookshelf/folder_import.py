# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""Bring a whole folder in at once: a drive of audiobooks, or a folder of ebooks (mirrors the full setup's
audiobook_drive.py, which turns a drive's audiobook folders into shelves, and book_import.py's folder run).

    python -m bookshelf.folder_import FOLDER [--dry-run] [--data DIR]

Every ebook file is added on its own. Every folder that holds audio files is one audiobook (its parts in natural
order); a single .m4b or .mp3 on its own is one too. The top-level folder each audiobook sits in becomes its shelf
(the Audiobooks page's "All audiobooks" menu). Files are copied into the library; duplicates are skipped and named,
as with uploads. --dry-run lists what would be added.
"""
import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

from .book_import import AUDIO_EXTS, Refused, _natural, ext_of

BOOK_EXTS = {"epub", "pdf", "mobi", "azw3", "html", "htm", "fb2", "cbz"}


def plan(root):
    """[(kind, shelf, [paths], name)] for everything under root."""
    root = Path(root)
    out = []
    for d, dirs, files in os.walk(root):
        dirs.sort(key=_natural)
        d = Path(d)
        rel = d.relative_to(root).parts
        shelf = rel[0] if rel else root.name
        audio = sorted((d / f for f in files if ext_of(f) in AUDIO_EXTS), key=lambda p: _natural(p.name))
        if len(audio) == 1 or (audio and all(ext_of(p.name) == "m4b" for p in audio)):
            out += [("audio", shelf, [p], p.stem) for p in audio]        # whole books, one file each
        elif audio:
            out.append(("audio", shelf, audio, d.name))                    # parts of one book
        out += [("book", shelf, [d / f], f) for f in sorted(files, key=_natural) if ext_of(f) in BOOK_EXTS]
    return out


def run(app, root, dry=False, say=print):
    added = skipped = 0
    for kind, shelf, paths, name in plan(root):
        if dry:
            say("  %s %s: %s" % (kind, shelf, name if kind == "audio" and len(paths) > 1 else paths[0].name))
            continue
        try:
            if kind == "book" or len(paths) == 1:
                with open(paths[0], "rb") as f:
                    staged = app.importer.receive(f, paths[0].stat().st_size, paths[0].name, "")
                rec = app.importer.ingest(staged, paths[0].name)
            else:   # copies, so the folder you named is never moved or changed
                tmp = Path(tempfile.mkdtemp(dir=str(app.importer.staging)))
                try:
                    copies = []
                    for i, src in enumerate(paths):
                        dst = tmp / ("%04d-%s" % (i, src.name))
                        shutil.copy2(str(src), str(dst))
                        copies.append(dst)
                    rec = app.importer._ingest_audio(copies, [p.name for p in paths], name)
                finally:
                    shutil.rmtree(tmp, ignore_errors=True)
        except Refused as e:
            skipped += 1
            say("  skipped: %s" % e)
            continue
        if rec.get("kind") == "audio":
            app.cat.set_raw(rec["id"], collection=shelf)
        added += 1
        say("  added: %s" % rec.get("title"))
    return added, skipped


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bookshelf.folder_import", description=__doc__.split("\n")[0])
    ap.add_argument("folder")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--data", default=os.environ.get("BOOKSHELF_DATA") or "data")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    from .server import App
    app = App(Path(a.data))
    added, skipped = run(app, a.folder, a.dry_run)
    if not a.dry_run:
        print("%d added, %d skipped." % (added, skipped))


if __name__ == "__main__":
    main()
