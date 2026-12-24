# bookshelf-template

A small self-hosted library for your **ebooks, fan fiction and audiobooks**: 3D bookshelves, a book page where you
can edit everything in place, an EPUB reader, an audiobook player that remembers where you were, and a
"Finished reading" shelf. One Python file starts it; it needs nothing beyond the standard library. It's built to be
reached privately over [Tailscale](https://tailscale.com), from your own devices only.

![The shelf, with four public-domain sample books, an invented sample fic and a sample audiobook](docs/screenshot.png)

*(The screenshot shows only sample data: public-domain books from Project Gutenberg with the shelf's own plain
covers, an invented fic, and a generated tone as an audiobook.)*

## What it does

- **Shelves** of books standing in 3D (Spines or Covers), or a **List**; **Series** (each series in order);
  **Fics**; **Audiobooks**; **Search** across title, author, series, tags, fandoms and relationships.
- **Hide sequels** (books in a series that aren't #1) and **Hide finished**, in every view, remembered per view.
  Their defaults are on the Settings page.
- **Finished reading**: mark a book finished from the shelf (the ✓ on a book), the list, the open book or its page.
  Finished books move to a *Finished reading* shelf at the bottom, newest first. An audiobook that plays to the end
  is marked finished by itself; it can be unmarked.
- **Upload** by drag-and-drop or file picker: EPUB, PDF, MOBI, AZW3, HTML, M4B/M4A, MP3, a folder of MP3s, or a zip
  of them (one audiobook). Each file's own metadata and cover are read (the EPUB's OPF, MOBI/AZW3 EXTH, PDF info,
  ID3 and MP4 tags). **Duplicates are skipped and named**: by AO3 work id, then file name, then title + author.
- **Fan fiction from AO3**: the downloads AO3 makes carry a preface with the work's tags. These become proper fields
  (fandoms, relationships, characters, additional tags, rating, warnings, category, language, words, chapters,
  complete or WIP, series and part, published and updated dates, work id and link, author pseuds including
  orphan_account). They're shown and editable on the book page, and fandom, rating, status and relationship are
  filters on the shelf.
- **Edit metadata in place** on the book page: title, authors, series and number, description, tags, publisher,
  date, ISBN, language, the fic fields, and the cover (upload or replace). Every save is kept in an **edit history**
  and can be **undone**, newest first.
- **Optional look-ups**, both off until you turn them on in Settings, and only when you press the button:
  - **Open Library**: shows what it found beside what you have; fills empty fields only unless you tick
    "also replace".
  - **AO3**: given the work's link or id, reads that **one public work page** to refresh the fields, or **checks a
    WIP for new chapters**. It's polite on purpose: one request at a time, several seconds apart, a plain
    descriptive User-Agent, obeys robots.txt, never logs in and never sends cookies. A work restricted to
    logged-in users is reported as such and the file's own metadata is kept. No bulk fetching.
- **Reader**: EPUBs in the browser, a chapter at a time, in a frame that can't run scripts. PDFs open in the
  browser's viewer; other formats download.
- **Audiobook player**: parts play in order as one book; speed; ±30 s; the place is saved every few seconds.
- **Calibre, optionally**: with "Use Calibre" on, uploads are added to your Calibre library too and edits are written
  back with `calibredb`; Settings can import an existing Calibre library. Without it, the app keeps its own folder
  and catalogue.

## Setup

You need Python 3.8 or newer.

```
git clone <this repository> bookshelf
cd bookshelf
python app.py
```

Open http://localhost:8150/. Your library, settings and catalogue are kept in `./data/` (never tracked by git).
Use `--data <folder>` or `BOOKSHELF_DATA` to keep them elsewhere, and `--port` for another port.

To try it with some books first: `python fetch_samples.py` downloads four public-domain books from Project
Gutenberg (and makes a short tone as an audiobook if ffmpeg is installed). It's the only time the project contacts
gutenberg.org.

Run the tests with `python -m unittest discover -s tests -t .`

## Reaching it from your other devices: Tailscale

The app only ever listens on `127.0.0.1`. To use it from your phone or laptop, it uses **Tailscale serve**, which
gives it an HTTPS address only devices on your own tailnet can open, like
`https://example-machine.example-tailnet.ts.net/`.

1. [Install Tailscale](https://tailscale.com/download) on the computer running the library and log in
   (`tailscale up`). Install it on your other devices with the same account.
2. Start the library with `python app.py --tailscale-serve` once, or turn on **Serve on my tailnet** in Settings.
   It runs `tailscale serve --bg --https=443 http://127.0.0.1:8150` and prints the address.
   If something else already uses that HTTPS port on the machine, it refuses rather than replace it: pick 8443 or
   10000 in Settings.
3. **Stop serving** in Settings turns off only this app's serve (`tailscale serve --https=<port> off`), leaving any
   other serve setup alone.

**Funnel is deliberately not used.** Funnel would put the library on the public internet; this project never runs
it, and you shouldn't turn it on for this port.

If Tailscale isn't installed or isn't logged in, `python app.py` says so and the library still works on this
computer at localhost.

### Who can use it

Tailscale serve tells the app who is asking (the `Tailscale-User-Login` and `Tailscale-User-Name` headers). The app
believes those headers **only on connections from 127.0.0.1**, which is where serve connects from; from anywhere
else they're ignored. In Settings:

- **Owner only** (default): only the owner. The owner is the login set in Settings, or the first login that visits.
- **Anyone on my tailnet**: everyone in your tailnet can read. (Tagged devices, which serve doesn't name, can read
  in this mode too.)
- **The owner and the logins below**: an allow-list.

Uploading, editing, marking finished and Settings are **owner-only** unless you tick "Others who can read may also
upload and edit". A browser on the computer itself (localhost) is the owner; set a **password** in Settings if
other people use that computer. Requests from anywhere other than this computer always need the password.

## Settings

All on the Settings page (owner only), saved in `data/settings.json`:

| Setting | What it does |
|---|---|
| Site title | the name in the header |
| Library folder | where uploaded files are kept (default `data/library`) |
| Use Calibre, Calibre library folder, calibredb path | the optional Calibre link |
| Theme | dark (true black) or light |
| The shelf shows | everything, books only, fics only, or audiobooks only |
| Default view, default sort | covers, spines or list; by author, title, series, recently added, newest published |
| Hide sequels / Hide finished by default | the toggles' starting state (each view then remembers yours) |
| Open Library look-ups, AO3 look-ups | off by default; nothing leaves the computer while they're off |
| Upload types, maximum upload size | which file types are taken, and how big (default 500 MB) |
| Serve on my tailnet, tailnet HTTPS port | Tailscale serve at start-up; 443, 8443 or 10000 |
| Who may read, owner's login, allowed logins, others can edit | see "Who can use it" |
| App port | the port on 127.0.0.1 (default 8150) |
| Password | for use on this computer without Tailscale; stored as a salted PBKDF2 hash |

Any setting can also come from the environment as `BOOKSHELF_<NAME>` (handy in containers; see
[docs/HOSTING.md](docs/HOSTING.md)). The environment wins over the page.

## Hosting it elsewhere

Don't want a computer always on? [docs/HOSTING.md](docs/HOSTING.md) walks through Azure Container Apps, Fly.io,
Google Cloud Run, a free or cheap VM, a NAS or a Raspberry Pi, with privacy first in each: Tailscale-only access,
private storage, backups, costs, and how to check only you can reach it. A `Dockerfile` and examples are in
`deploy/`.

## Privacy and security

- **No telemetry**, no analytics, no fonts or scripts from other sites. The only outside requests are the two
  optional look-ups above, made only when you turn them on and press the button, and `fetch_samples.py` if you
  run it.
- Uploaded files are stored and parsed as data, **never run**. File names are cleaned; paths can't leave the library
  folder; the EPUB reader serves only names inside the book's own zip; uploads have a size cap.
- Every page escapes book metadata; a strict Content-Security-Policy blocks inline scripts; book text is shown with
  scripts switched off.
- Every change (POST) needs a CSRF token and a same-origin request. Other Host names are refused.
- Request logs aren't written.

## How this differs from a full setup

This is a starting point, simpler on purpose than the personal setup it came from:

- One library and one catalogue (SQLite), rather than a large Calibre library read directly.
- No curated "to-read" bookshelf with drag-to-reorder, no reading-aloud voice, no per-person reading places beyond
  the shared audiobook place, no genre presets or tag Only/Hide panel.
- Covers you don't upload are drawn plainly by the shelf; there's no cover-colour sampling or spine pictures.
- The look-ups are limited to Open Library and single AO3 work pages; no batch metadata clean-up.
- The reader is deliberately plain (chapter by chapter, text size, remembers your place in that browser).

## Licence

GPL-3.0-or-later: see [LICENSE](LICENSE). The dark theme's colours follow
[SmallPages](https://github.com/9-7-8/SmallPages)' `theme.css` (also GPL-3.0-or-later).
