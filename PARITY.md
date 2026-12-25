# Parity with the full setup

This template is the shareable twin of a personal library dashboard. The rule: **a change to one is made in the
other**, so the two stay at parity. This file maps every feature to where it lives on both sides and lists the only
differences that are allowed.

In the right-hand columns, paths are relative to the personal dashboard's code folder (`Dashboard/`). Its data files
and hosts are deliberately not named here.

## Allowed differences (and only these)

1. **Privacy.** The template carries none of the owner's data: no books, covers, spine art or textures, notes, paths,
   machine or tailnet names, logins. Its samples are public-domain books with drawn covers and an invented fic.
   Shelves the full setup builds from the owner's private notes (reading checklists, their spine pictures) and its
   library-card audiobook source exist only there; the shared scripts keep those code paths, dormant here.
2. **Calibre is optional here.** The full setup reads a large Calibre library directly and writes it with
   `calibredb`, through a queue that waits while anything else is using Calibre. The template keeps its own folder
   and SQLite catalogue, and writes to Calibre with `calibredb` straight away when "Use Calibre" is on.
3. **Hosting** (`Dockerfile`, `deploy/`, `docs/HOSTING.md`, the password, access modes in Settings) is template-only:
   the full setup is self-hosted on one machine, configured in code, and never runs in a container.

## Shared files (identical, apart from comments)

| Template | Full setup | How |
|---|---|---|
| `static/books3d.js`, `static/books3d.css` | `static/books3d.js`, `static/books3d.css` | copied by the full setup's `template_sync.py`, which drops personal comments and refuses to write if anything personal is left |
| `static/booksread.js` | `static/booksread.js` | same |
| `bookshelf/ao3.py` | `ao3.py` | same (each keeps its own docstring) |
| `static/foliate/` | `static/foliate/` | foliate-js, unchanged (MIT) |

Because the scripts are shared, both servers answer the same routes (`/books/data`, `/books/info`, `/books/edit`,
`/books/shelf`, `/books/report`, `/books/place`, `/books/voice` and the rest; see `bookshelf/books_api.py`) and send
the same short book records (`k t a s si g d ad f cv cu p h c l ar sp fin fic`).

## Module map

| Template | Full setup | Notes |
|---|---|---|
| `bookshelf/books_api.py` `get` / `post` | `bookshelf.py` `get` / `post` / `upload` / `dupcheck` | the shelves' routes |
| `bookshelf/books_api.py` `short`, `info` | `calibre_books.py` `compact` / `info`, `audiobook_shelf.py` `listing` | keys: `c<id>` books, `a:lib:<id>` audiobooks (full setup: `a:<shelf>:<n>`) |
| `bookshelf/catalogue.py` | `calibre_books.py` `catalog` (Calibre's `metadata.db`) | allowed difference 2 |
| `bookshelf/catalogue.py` `edit` / `undo` / `history` | `book_edit.py` `edit` / `undo` / `history` | history in SQLite vs `edit-history.json` |
| `bookshelf/catalogue.py` `set_finished` | `book_finished.py` | |
| `bookshelf/library_state.py` `shelf` / `shelf_set` | `bookshelf.py` `shelf` / `shelf_set` | the Bookshelf |
| `bookshelf/library_state.py` `mark_set` | `bookshelf.py` `mark_set` | marks only; nothing is deleted |
| `bookshelf/library_state.py` reports | `book_reports.py` | the four kinds |
| `bookshelf/library_state.py` `place` / `place_set`, `person_of` | `library_people.py` | each person's places |
| `bookshelf/audiobooks.py` `save_place` | `audiobooks.py` `place_set`, `library_people.listen_set` | the owner's ending marks finished |
| `bookshelf/voice.py`, `bookshelf/voice_worker.py` | `book_voice.py`, `book_voice_worker.py` | optional here; one voice swapped for privacy |
| `bookshelf/covers.py` | `calibre_books.py` `thumb` / `_colour` / `colours` | Pillow optional here |
| `bookshelf/cleanup.py` `metadata` | `book_metadata.py` | dry run first |
| `bookshelf/cleanup.py` `duplicates` | `book_dedupe.py` | trash folder vs Recycle Bin |
| `bookshelf/cleanup.py` `reports` / `report-fix` | `book_report_fix.py` | |
| `bookshelf/folder_import.py` | `audiobook_drive.py`, `book_import.py` (folder run) | copies in vs plays in place |
| `bookshelf/book_import.py`, `book_metadata.py`, `audiobook_meta.py` | `book_import.py`, `audiobook_meta.py` | uploads and file metadata |
| `bookshelf/pages.py` `books_page` / `read_page` | `bookshelf.py` `page` / `read_page` | |
| `bookshelf/tailscale.py` | the dashboard's and Library site's `Tailscale-User-Login` checks | |
| `bookshelf/pages.py` access roles (`data-guest`) | `library_site.py` (guest view for friends) | |

## Feature map

Every row is on both sides.

| Feature | Template | Full setup |
|---|---|---|
| Books, Bookshelf, Audiobooks pages | `/books/library`, `/books/shelf`, `/books/audio` | same addresses |
| 3D shelves, Spines / Covers | `books3d.js` | same file |
| Shelves / List / Series layouts | `books3d.js` `layout`, `drawAlt`, `listTable` | same file |
| Sorts incl. author by shelf, random | `books3d.js` `SORTS` | same file |
| Search incl. descriptions | `books3d.js` `matches` + `/books/descsearch` | same |
| Genre presets, tag Only/Hide panel | `books3d.js` `PRESETS`, `tagUI` | same file |
| Hide sequels, Hide finished | `books3d.js` | same file |
| Finished reading shelf, ✓ toggle, Mark finished | `books3d.js`; `/books/finished` | same |
| Audiobook end marks finished | `audiobooks.save_place` | `audiobooks.place_set` |
| The Bookshelf, drag to reorder | `books3d.js` `dragging`; `library_state.shelf_set` | `bookshelf.shelf_set` |
| Mark for deletion (a list) | `/books/mark` | same |
| Report issue (four kinds), resolve | `/books/report` | same |
| Edit in place, history, undo, cover | `books3d.js` `editor`; `/books/edit` `/books/undo` `/books/coverset` | same (Calibre writes queued there) |
| Open Library and AO3 look-ups, WIP update check (off by default) | `/books/lookup`, `/books/settings` | same |
| AO3 fields from the file, AO3 filters, Fan fiction filter | `ao3.parse_preface`; `books3d.js` | same |
| Download (best format) | `books3d.js` `bestFmt`; `/books/file?fmt=` | same |
| Add books (upload) with duplicate check | `/books/dupcheck`, `/books/upload`; Upload page | same; Books tab |
| Duplicate order: AO3 work id, file name, title + author | `catalogue.find_dup` | `book_import.dup_of` |
| Reader: OLED dark, Beige, Light, text size, fonts, slider | `booksread.js` | same file |
| Read aloud: voices, speed, highlight, resume | `booksread.js`; `/books/voice`; `voice.py` | same; `book_voice.py` |
| Each person's reading, voice and listening places | `library_state`, `audiobooks` | `library_people` |
| Guests see the shelves without the owner's buttons | role `reader` → `data-guest` | Library site |
| Cover thumbnails and colours | `covers.py` (Pillow) | `calibre_books.thumb` |
| Spine pictures | the data folder's `spines/` (your own) | the owner's spine pictures (privacy) |
| Batch metadata clean-up, duplicates, report fixes | `python -m bookshelf.cleanup` | `book_metadata.py`, `book_dedupe.py`, `book_report_fix.py` |
| A folder of audiobooks or ebooks at once, shelves by folder | `python -m bookshelf.folder_import` | `audiobook_drive.py` |
| Audiobook player that remembers the place | `/audio/listen`, `player.js` | `/audio/listen` |
| Tailscale serve + identity headers | `tailscale.py` | dashboard, Library site |

- White-cover check (2026-12-24): owner `Dashboard/cover_white_check.py` (writes a note in the vault) ↔ template `tools/white_covers.py` (prints a list, writes `white-covers.json`). Same rule: over 90% of pixels with all three colours ≥ 235; flags only.
- Covers that fail to load retry twice, 2.5 s and 5 s later (`books3d.js`, both).

## Not ported, and why

- Shelves filled from the owner's private notes (reading checklists, ✓ ticks, and the spine pictures that go with
  them) and the library-card audiobook source: these are the owner's own data and accounts (difference 1).
- The 3D Media shelf's book picks (`library_pick.py`) and the phone Library of epubs kept beside the owner's notes
  (`library.py`): parts of other pages of the dashboard, not of Books, Bookshelf or Audiobooks.
