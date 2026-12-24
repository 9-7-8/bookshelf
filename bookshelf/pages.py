# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""The HTML pages. Every value from a book, a setting or a request goes through esc() (or into the JSON blob, whose
"</" is broken so it can't end the script element). The pages' scripts build the rest with textContent."""
import html
import json

from .settings import ALL_TYPES

NAV = [("/", "Shelf"), ("/list", "List"), ("/series", "Series"), ("/fics", "Fics"), ("/audio", "Audiobooks"),
       ("/upload", "Upload"), ("/settings", "Settings")]


def esc(s):
    return html.escape("" if s is None else str(s), quote=True)


def blob(data):
    return (json.dumps(data, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--"))


def layout(settings, title, body, csrf, here="", role="owner", scripts=(), body_class=""):
    nav = "".join("<a href='%s'%s>%s</a>" % (u, " aria-current='page'" if u == here else "", esc(n))
                  for u, n in NAV if role == "owner" or u not in ("/upload", "/settings"))
    js = "".join("<script src='/static/%s' defer></script>" % esc(s) for s in scripts)
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex'>"
            "<meta name='csrf' content='%s'><title>%s</title>"
            "<link rel='icon' href='/static/favicon.svg' type='image/svg+xml'>"
            "<link rel='stylesheet' href='/static/theme.css'><link rel='stylesheet' href='/static/books3d.css'>%s</head>"
            "<body class='theme-%s %s' data-role='%s'><header class='top'><a class='brand' href='/'>%s</a><nav>%s</nav>"
            "<form class='qs' action='/search' role='search'><input type='search' name='q' placeholder='Search' aria-label='Search'></form>"
            "</header><main>%s</main></body></html>"
            % (esc(csrf), esc(title), js, esc(settings["theme"]), esc(body_class), esc(role), esc(settings["site_title"]), nav, body))


def shelf_page(settings, csrf, mode, role, q=""):
    titles = {"shelf": "Shelf", "list": "List", "search": "Search", "audio": "Audiobooks", "fics": "Fics"}
    here = {"shelf": "/", "list": "/list", "audio": "/audio", "fics": "/fics"}.get(mode, "")
    cfg = {"mode": mode, "q": q, "view": "list" if mode == "list" else settings["default_view"],
           "sort": settings["default_sort"], "hideSequels": settings["hide_sequels_default"],
           "hideFinished": settings["hide_finished_default"], "shows": settings["shelf_shows"], "owner": role == "owner"}
    body = "<div id='books' data-mode='%s'></div><script type='application/json' id='bkcfg'>%s</script>" % (esc(mode), blob(cfg))
    return layout(settings, "%s · %s" % (titles.get(mode, "Shelf"), settings["site_title"]), body, csrf, here, role,
                  ["books3d.js"], "bk-audio" if mode == "audio" else "")


def series_page(settings, csrf, role):
    cfg = {"mode": "series", "q": "", "view": "covers", "sort": "series", "hideSequels": False,
           "hideFinished": settings["hide_finished_default"], "shows": "all", "owner": role == "owner"}
    body = "<div id='books' data-mode='series'></div><script type='application/json' id='bkcfg'>%s</script>" % blob(cfg)
    return layout(settings, "Series · " + settings["site_title"], body, csrf, "/series", role, ["books3d.js"])


def book_page(settings, csrf, rec, role):
    cfg = {"id": rec["id"], "owner": role == "owner", "ol": bool(settings["openlibrary_enabled"]),
           "ao3": bool(settings["ao3_enabled"])}
    body = ("<div id='bookpage'><noscript>%s</noscript></div><script type='application/json' id='bpcfg'>%s</script>"
            % (esc(rec.get("title")), blob(cfg)))
    return layout(settings, "%s · %s" % (rec.get("title"), settings["site_title"]), body, csrf, "", role,
                  ["books3d.js", "bookpage.js"])


def upload_page(settings, csrf, role):
    acc = ",".join("." + t for t in settings["allowed_types"])
    body = ("<section class='card upl'><h1>Upload</h1>"
            "<p class='lede'>Drop books, fics or audiobooks here, or pick them. Allowed: %s, up to %d MB each. "
            "A folder of MP3s, or a zip of them, becomes one audiobook. Each file's own title, author and cover are read; "
            "anything already in the library is skipped and named.</p>"
            "<div class='dropzone' tabindex='0'>Drop files or a folder here"
            "<div><button type='button' class='pick'>Choose files</button> <button type='button' class='pickdir'>Choose a folder</button></div></div>"
            "<input type='file' class='files' multiple hidden accept='%s'><input type='file' class='dir' hidden webkitdirectory>"
            "<ol class='log' aria-live='polite'></ol></section>"
            % (esc(", ".join(settings["allowed_types"])), settings["max_upload_mb"], esc(acc)))
    return layout(settings, "Upload · " + settings["site_title"], body, csrf, "/upload", role, ["upload.js"])


def _check(name, on, label, hint=""):
    return ("<label class='chk'><input type='checkbox' name='%s'%s> %s</label>%s"
            % (name, " checked" if on else "", esc(label), "<small class='hint'>%s</small>" % esc(hint) if hint else ""))


def _select(name, cur, opts):
    return "<select name='%s'>%s</select>" % (name, "".join(
        "<option value='%s'%s>%s</option>" % (esc(v), " selected" if v == cur else "", esc(n)) for v, n in opts))


def settings_page(settings, csrf, role, ts, serving, msg=""):
    s = settings
    ts_line = (("Serving at <a href='https://%s/'>https://%s/</a>" % (esc(ts["dns"]), esc(ts["dns"])) if serving else
                "Tailscale is running (%s), not serving this app yet." % esc(ts["dns"] or "no name"))
               if ts.get("running") else esc(ts.get("message", "")))
    types = "".join("<label class='chk'><input type='checkbox' name='allowed_types' value='%s'%s> %s</label>"
                    % (t, " checked" if t in s["allowed_types"] else "", t) for t in ALL_TYPES)
    body = ("<section class='card settings'><h1>Settings</h1>%s"
            "<form method='post' action='/settings'><input type='hidden' name='csrf' value='%s'>"
            "<fieldset><legend>Library</legend>"
            "<label>Site title <input name='site_title' value='%s' maxlength='80'></label>"
            "<label>Library folder <input name='library_dir' value='%s' placeholder='(the data folder&#39;s library/)'></label>"
            "%s<label>Calibre library folder <input name='calibre_library' value='%s'></label>"
            "<label>calibredb path <input name='calibredb_path' value='%s' placeholder='(found on PATH)'></label></fieldset>"
            "<fieldset><legend>Look</legend><label>Theme %s</label><label>The shelf shows %s</label>"
            "<label>Default view %s</label><label>Default sort %s</label>%s%s</fieldset>"
            "<fieldset><legend>Metadata look-ups (off: nothing leaves this computer)</legend>%s%s</fieldset>"
            "<fieldset><legend>Uploads</legend><div class='types'>%s</div>"
            "<label>Maximum upload size (MB) <input type='number' name='max_upload_mb' min='1' max='10000' value='%d'></label></fieldset>"
            "<fieldset><legend>Tailscale</legend><p class='status'>%s</p>%s"
            "<label>Tailnet HTTPS port %s</label>"
            "<label>Who may read %s</label>"
            "<label>Owner's Tailscale login <input name='owner_login' value='%s' placeholder='(the first login seen)'></label>"
            "<label>Allowed logins, one per line <textarea name='allowlist' rows='3'>%s</textarea></label>%s"
            "<label>App port on 127.0.0.1 <input type='number' name='port' min='1024' max='65535' value='%d'></label></fieldset>"
            "<button type='submit' class='primary'>Save settings</button></form>"
            "<form method='post' action='/settings/tailscale' class='inline'><input type='hidden' name='csrf' value='%s'>"
            "<button name='action' value='on'>Serve on my tailnet now</button> <button name='action' value='off'>Stop serving</button></form>"
            "<form method='post' action='/settings/password' class='inline'><input type='hidden' name='csrf' value='%s'>"
            "<fieldset><legend>Password (for use on this computer without Tailscale)</legend>"
            "<label>New password <input type='password' name='password' autocomplete='new-password'></label>"
            "<small class='hint'>Leave empty and save to remove it. %s</small>"
            "<button type='submit'>Save password</button></fieldset></form>"
            "<form method='post' action='/settings/import-calibre' class='inline'><input type='hidden' name='csrf' value='%s'>"
            "<button type='submit'%s>Import my Calibre library</button></form></section>"
            % ("<p class='msg'>%s</p>" % esc(msg) if msg else "", esc(csrf),
               esc(s["site_title"]), esc(s["library_dir"]),
               _check("calibre_enabled", s["calibre_enabled"], "Use Calibre", "Uploads are added to Calibre too, and edits written back."),
               esc(s["calibre_library"]), esc(s["calibredb_path"]),
               _select("theme", s["theme"], [("dark", "Dark"), ("light", "Light")]),
               _select("shelf_shows", s["shelf_shows"], [("all", "Everything"), ("books", "Books only"), ("fics", "Fics only"), ("audio", "Audiobooks only")]),
               _select("default_view", s["default_view"], [("covers", "Covers"), ("spines", "Spines"), ("list", "List")]),
               _select("default_sort", s["default_sort"], [("author", "Author"), ("title", "Title"), ("series", "Series"), ("added", "Recently added"), ("date", "Newest published"), ("finished", "Recently finished")]),
               _check("hide_sequels_default", s["hide_sequels_default"], "Hide sequels by default"),
               _check("hide_finished_default", s["hide_finished_default"], "Hide finished books by default"),
               _check("openlibrary_enabled", s["openlibrary_enabled"], "Open Library look-ups", "Fetches from openlibrary.org only when you press Fetch on a book."),
               _check("ao3_enabled", s["ao3_enabled"], "AO3 look-ups", "One public work page at a time, only when you press it; obeys robots.txt, never logs in."),
               types, s["max_upload_mb"], ts_line,
               _check("tailscale_serve", s["tailscale_serve"], "Serve on my tailnet when the app starts", "Runs tailscale serve (never Funnel)."),
               _select("tailscale_https_port", str(s["tailscale_https_port"]), [("443", "443"), ("8443", "8443"), ("10000", "10000")]),
               _select("access_mode", s["access_mode"], [("owner", "Owner only"), ("tailnet", "Anyone on my tailnet"), ("allowlist", "The owner and the logins below")]),
               esc(s["owner_login"]), esc("\n".join(s["allowlist"])),
               _check("others_can_edit", s["others_can_edit"], "Others who can read may also upload and edit"),
               s["port"], esc(csrf), esc(csrf),
               "A password is set." if s["password_hash"] else "No password is set.", esc(csrf),
               "" if s["calibre_enabled"] else " disabled"))
    return layout(settings, "Settings · " + settings["site_title"], body, csrf, "/settings", role)


def reader_page(settings, csrf, rec, spine, role):
    cfg = {"id": rec["id"], "title": rec.get("title"), "spine": spine}
    body = ("<div class='reader'><div class='rbar'><a href='/book/%d'>&larr; %s</a><span class='ch'></span>"
            "<button type='button' class='prev'>Previous</button><button type='button' class='next'>Next</button>"
            "<button type='button' class='smaller' aria-label='Smaller text'>A&minus;</button><button type='button' class='bigger' aria-label='Bigger text'>A+</button></div>"
            "<iframe class='page' sandbox='allow-same-origin' title='Book text'></iframe></div>"
            "<script type='application/json' id='rdcfg'>%s</script>" % (rec["id"], esc(rec.get("title")), blob(cfg)))
    return layout(settings, "%s · reading" % rec.get("title"), body, csrf, "", role, ["reader.js"], "reading")


def listen_page(settings, csrf, rec, place, role):
    parts = [{"n": i, "name": f.get("orig") or f.get("path")} for i, f in enumerate(rec.get("files", []))]
    cfg = {"id": rec["id"], "title": rec.get("title"), "authors": rec.get("authors"), "parts": parts, "place": place,
           "cover": bool(rec.get("cover")), "finished": rec.get("finished_at") or "", "owner": role == "owner"}
    body = ("<section class='card player'><div class='pcov'></div><div class='pmain'><h1></h1><p class='by'></p>"
            "<audio controls preload='metadata'></audio><div class='pctl'><button type='button' data-j='-30'>&minus;30 s</button>"
            "<button type='button' data-j='30'>+30 s</button><label>Speed <select class='rate'><option>0.8</option><option selected>1</option>"
            "<option>1.2</option><option>1.5</option><option>2</option></select></label></div>"
            "<ol class='parts'></ol><p class='pstate' aria-live='polite'></p><p><a href='/book/%d'>Book page</a></p></div></section>"
            "<script type='application/json' id='lscfg'>%s</script>" % (rec["id"], blob(cfg)))
    return layout(settings, "%s · listening" % rec.get("title"), body, csrf, "/audio", role, ["player.js"], "bk-audio")


def login_page(settings, csrf, msg=""):
    body = ("<section class='card login'><h1>%s</h1>%s<form method='post' action='/login'>"
            "<input type='hidden' name='csrf' value='%s'><label>Password <input type='password' name='password' autofocus></label>"
            "<button type='submit' class='primary'>Open</button></form></section>"
            % (esc(settings["site_title"]), "<p class='msg'>%s</p>" % esc(msg) if msg else "", esc(csrf)))
    return layout(settings, "Log in", body, csrf, "", "none")


def message_page(settings, csrf, title, text, status_role="none"):
    body = "<section class='card'><h1>%s</h1><p>%s</p></section>" % (esc(title), esc(text))
    return layout(settings, title, body, csrf, "", status_role)
