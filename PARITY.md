# Parity with the full setup

This template is the shareable twin of a personal library dashboard. The rule: **a change to one is made in the
other**, so the two stay at parity. This file maps each feature to where it lives on both sides, lists the only
differences that are allowed, and lists the gaps still open.

In the right-hand column, paths are relative to the personal dashboard's code folder (`Dashboard/`). Its data files
and hosts are deliberately not named here.

## Allowed differences (and only these)

1. **Privacy.** The template carries none of the owner's data: no books, covers, textures, art, paths, machine or
   tailnet names, logins or notes. Its samples are public-domain books with drawn covers and an invented fic.
2. **Calibre is optional here.** The full setup reads a large Calibre library directly (read-only) and imports
   through `calibredb`; the template keeps its own folder and SQLite catalogue, and uses Calibre only if turned on.
   Because of that, metadata *editing* writes to the template's catalogue (and to Calibre with `calibredb` when it's
   on), while the full setup keeps Calibre read-only and stores its own state in data files.
3. **Hosting** (`Dockerfile`, `deploy/`, `docs/HOSTING.md`) is template-only: the full setup is self-hosted on one
   machine and never runs in a container.

## Module map

| Template | Full setup | Notes |
|---|---|---|
| `bookshelf/bookshelf.py` `get` / `post` | `bookshelf.py` `get` / `post` | the routes; both answer `/books/*` style JSON for the shelf script |
| `bookshelf/catalogue.py` `compact` | `calibre_books.py` `compact`, `audiobook_shelf.py` `listing` | **same short keys** (`k t a s si g d ad f cv cu p h fin fic`) so `books3d.js` is the same on both |
| `bookshelf/catalogue.py` `Catalogue` | `calibre_books.py` `catalog` / `info` | own SQLite vs Calibre's `metadata.db` (allowed difference 2) |
| `bookshelf/calibre_books.py` | `book_import.py` (`calibredb add`), `calibre_books.py` | optional here |
| `bookshelf/book_import.py` `Importer.receive` / `ingest`, `safe_name` | `book_import.py` `save_upload` / `run` | uploads |
| `bookshelf/catalogue.py` `find_dup` | `book_import.py` `dup_of` | order: AO3 work id, file name, title + author |
| `bookshelf/book_metadata.py` `epub_meta` | `book_metadata.py` `epub_meta`, `book_import.py` `_file_meta` | reading a file's own metadata |
| `bookshelf/audiobook_meta.py` `tidy`, tag readers | `audiobook_meta.py` `tidy` | "Title (Series, Book 1)" names |
| `bookshelf/audiobooks.py` `save_place` | `audiobooks.py` `place_set` | `{part, t, fraction, done}`; the end marks the book finished on both |
| `bookshelf/ao3.py` | `ao3.py` (a copy) | **identical files**: copy changes across |
| `static/books3d.js`, `static/books3d.css` | `static/books3d.js`, `static/books3d.css` | the shelves; same structure (`matches`, `SORTS`, `pack`, `rowEl`, `draw`, `bookEl`, detail view) |
| `bookshelf/tailscale.py` | the dashboard's own `tailscale serve` + `Tailscale-User-Login` check | both run behind Tailscale serve and trust its headers |

## Feature map

| Feature | Template | Full setup |
|---|---|---|
| 3D shelves, Spines / Covers | `books3d.js` `bookEl`, `spineHTML`, `coverHTML` | same functions |
| Search | `books3d.js` `matches`; server copy `filters.matches` | `books3d.js` `matches` (+ `/books/descsearch` for descriptions) |
| Hide sequels | `books3d.js` `hideSeq`; `filters.matches` | `books3d.js` `hideSeq` |
| **Hide finished** | `books3d.js` `hideFin` (pref `hfin`); `filters.matches`; default in Settings | `books3d.js` `hideFin` (pref `hfin`) |
| **Finished reading shelf** at the bottom, newest first | `books3d.js` `draw` (the `finished` section); `filters.view` | `books3d.js` `finShelf` / `byFin`, in Books, Bookshelf and Audiobooks |
| **Finished state** | `catalogue.set_finished`, `POST /api/book/<id>/finished` | `book_finished.py` `finished_set`, `POST /books/finished` (a data file; Calibre has no read column) |
| Quick ✓ toggle on a book, Mark finished in the open book | `books3d.js` `.fin`, detail menu | `books3d.js` `.finq`, detail menu `finished` |
| Audiobook end marks finished | `audiobooks.save_place` | `audiobooks.place_set` → `book_finished` |
| **AO3 fields from the file** | `ao3.parse_preface` via `book_metadata` | `ao3.parse_preface` via `calibre_books.fic` (cached) |
| **AO3 filters**: fandom, rating, status, relationship | `books3d.js` toolbar `.ficf`; `filters.matches` | `books3d.js` `ficSelects`, `matches` |
| AO3 fields shown in the open book | `books3d.js` `info` | `books3d.js` `info` (`x.fic`) |
| Download button | detail menu | detail menu `download` |
| Duplicate check on upload | `find_dup` | `dup_of` |
| Tailscale serve + identity headers | `tailscale.py` | the dashboard and the Library site |

## Gaps still open (to close, one side or the other)

Template features the full setup doesn't have yet:

- In-place **metadata editing** with history and undo, cover replace, Open Library preview (the full setup keeps
  Calibre read-only; this would need a vault-side overlay or calibredb writes).
- The **AO3 online look-up** and "check for updates" (the module is there in `ao3.py`; no button yet).
- AO3 fields **editable** (shown, not editable, in the full setup).
- The **List** and **Series** views, the **Fics** view.
- Settings page (the full setup is configured in code).

Full-setup features the template simplifies (see the README's "How this differs"):

- The curated Bookshelf with drag-to-reorder, marks for deletion, issue reports, genre presets and the tag
  Only/Hide panel, per-person reading places, read-aloud, Libby, cover colour sampling and spine pictures.
