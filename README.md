# bookshelf-template

A small self-hosted library for your **ebooks, fan fiction and audiobooks**: 3D bookshelves, a curated Bookshelf you
order by dragging, in-place editing with undo, a full reader (themes, fonts, read-aloud voices), an audiobook player
that remembers where each person was, issue reports and batch clean-ups. One Python file starts it; it needs nothing
beyond the standard library (Pillow and the voice are optional). It's built to be reached privately over
[Tailscale](https://tailscale.com), from your own devices only.

![The Books page, with four public-domain sample books](docs/screenshot.png)

*(The screenshot shows only sample data: public-domain books from Project Gutenberg, with the shelf's own plain
covers.)*

## What it does

- **Books, Bookshelf, Audiobooks**: books standing on 3D shelves, as **Spines** or **Covers**, laid out as
  **Shelves**, a **List** or **Series** (each series in order). Sort by author, title, series, recently added,
  newest published, rating, length, *author by shelf* (an author with several books gets a shelf of their own) or
  random. **Search** covers title, author, series, tags and descriptions.
- **The Bookshelf**: your to-read list. Add a book from its card (*Add to shelf*); drag books to reorder them (on a
  phone, hold one a moment first).
- **Kinds of book and tags**: genre presets (Fantasy, Sci-fi, Romance, Cozy, Horror and thriller, Memoir, History,
  Life advice, Cookbooks and more), each a group of *Only* and *Hide* tags read from your own books' tags; and a
  **tag panel** to show only books with some tags and hide books with others, any number of each.
- **Hide sequels** (books in a series that aren't #1) and **Hide finished**, remembered.
- **Finished reading**: the ✓ on a book, or *Mark finished* on its card; finished books move to a *Finished
  reading* shelf at the bottom, newest first. An audiobook played to the end is marked finished by itself.
- **The book's card**: the book in 3D (drag to turn it), everything known about it, and Preview, Add to shelf,
  Mark for deletion (a list only: nothing is deleted), Mark finished, **Edit**, **Report issue**, Download.
- **Edit in place**: title, authors, series and number, description, tags, publisher, date, ISBN, language, the fan
  fiction fields and the cover. Every save is kept in an **edit history** and can be **undone**, newest first.
- **Report issue**: anyone who can read can report a bad or missing cover, missing metadata, mismatched metadata or
  something else, with a note. The owner sees them on the book and resolves them.
- **Optional look-ups**, off until you turn them on (Settings, or *Look-up settings* in the editor), and only when
  you press the button; they only propose, and nothing changes until you tick and apply:
  - **Open Library**: titles, authors, descriptions, tags, covers.
  - **AO3**: given the work's link or id, reads that **one public work page**, or **checks a WIP for new
    chapters**. One request at a time, several seconds apart, a plain User-Agent, robots.txt obeyed, never logs
    in, never sends cookies. A work restricted to logged-in users is reported as such. No bulk fetching.
- **Fan fiction from AO3**: the preface AO3 puts in its downloads becomes proper fields (fandoms, relationships,
  characters, tags, rating, warnings, category, words, chapters, complete or WIP, series, dates, work id, pseuds);
  fandom, rating, status and relationship are filters on the shelves, and *Fan fiction (AO3)* is a filter of its own.
- **Upload**: *Add books* on the shelf, or the Upload page (drag and drop: EPUB, PDF, MOBI, AZW3, HTML, M4B/M4A,
  MP3, a folder of MP3s, or a zip of them). Each file's own metadata and cover are read. **Duplicates are skipped and
  named**: by AO3 work id, then file name, then title + author.
- **Reader** (foliate-js): EPUB, MOBI, AZW3, FB2 and CBZ in pages; **OLED dark** by default, Beige and Light; bigger
  or smaller text; the book's font, Serif, Palatino, Sans or Lexend; a place slider and chapter name. Each person's
  place is saved and the book reopens there. PDFs open in the browser's own viewer. A book's own scripts never run.
- **Read aloud** (optional, see below): nine voices and a speed, sentence by sentence and highlighted, made a couple
  of sentences ahead so nothing waits for the whole book; where the voice paused is saved per person and offered on
  the book's card (*Resume listening*).
- **Audiobook player**: parts play in order as one book; speed; ±30 s; each person's place is saved every few
  seconds.
- **Cover colours** (optional, with Pillow): each cover's commonest colour paints the book's spine and edges, and
  thumbnails keep the shelves quick. Spines are drawn from that colour and the title; your own spine picture for a
  book can go in the data folder's `spines/` as `<book id>.jpg`.
- **Batch clean-ups**, always a dry run first: `python -m bookshelf.cleanup metadata` (broken author names, titles
  carrying their author, records that describe a different book than the file, missing details from Open Library
  with `--online`), `duplicates` (extra copies to the data folder's `trash/`), `reports` and `report-fix` (turn the
  open issue reports into a batch, fill it in, apply it). Each writes a report to `data/reports/` and backs up the
  catalogue before `--apply`; every change is an ordinary edit, undoable from the book.
- **A whole folder at once**: `python -m bookshelf.folder_import FOLDER` (a drive of audiobooks or a folder of
  ebooks; each audio folder is one audiobook, its top folder its shelf; copied in, duplicates skipped; `--dry-run`).
- **Calibre, optionally**: with "Use Calibre" on, uploads are added to your Calibre library too and edits are written
  back with `calibredb`; Settings can import an existing Calibre library.
- **Who's reading**: through Tailscale each person is their login, with their own places; people who may read but
  not edit see the shelves without the owner's buttons.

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

Optional extras:

- `pip install Pillow` for cover thumbnails and cover colours.
- **Read aloud**: the voices are [Kokoro](https://github.com/thewh1teagle/kokoro-onnx) (Apache-2.0 model,
  MIT runtime), run on your own computer. In a Python of your choice (a virtual environment is easiest):
  `pip install kokoro-onnx soundfile numpy` (soundfile needs libsndfile 1.1 or newer for MP3). Download
  `kokoro-v1.0.onnx` and `voices-v1.0.bin` from that project's releases into one folder. Then, in Settings, put
  that Python's path under *Python with the voice packages* and the folder under *Folder with the voice model files*.
  Nothing is downloaded for you and no model is included here; until it's set up, the reader says
  *Voice not installed* and everything else works.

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
| Default view, default sort | covers or spines; by author, title, series, recently added, newest published |
| Hide sequels / Hide finished by default | the toggles' starting state (each view then remembers yours) |
| Open Library look-ups, AO3 look-ups | off by default; nothing leaves the computer while they're off |
| Read aloud: the voice's Python and model folder | optional; see Setup |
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
- Every page escapes book metadata (descriptions are shown as plain text); a strict Content-Security-Policy blocks
  inline scripts, and in the reader a book's own scripts can't run.
- Every change (POST) needs a CSRF token and a same-origin request. Other Host names are refused.
- Request logs aren't written.

## Parity

This is the shareable twin of a personal library setup, and the two are kept at parity: a feature added to one is
added to the other. The only differences allowed are privacy (none of the owner's data), Calibre being optional
here, and hosting; see [PARITY.md](PARITY.md).

## Licence

GPL-3.0-or-later: see [LICENSE](LICENSE). The reader's engine, `static/foliate/`, is
[foliate-js](https://github.com/johnfactotum/foliate-js) (MIT; its licence is in that folder). The dark theme's colours follow
[SmallPages](https://github.com/9-7-8/SmallPages)' `theme.css` (also GPL-3.0-or-later).
