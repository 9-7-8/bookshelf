# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""Settings, kept in <data dir>/settings.json (never tracked by git).

The data directory is ./data next to app.py unless BOOKSHELF_DATA or --data says otherwise.
"""
import hashlib
import hmac
import json
import os
import secrets
import threading
from pathlib import Path

ALL_TYPES = ["epub", "pdf", "mobi", "azw3", "html", "m4b", "m4a", "mp3", "zip"]

DEFAULTS = {
    "site_title": "Bookshelf",
    "library_dir": "",              # empty = <data dir>/library
    "calibre_enabled": False,
    "calibre_library": "",          # folder holding Calibre's metadata.db
    "calibredb_path": "",           # empty = look for calibredb on PATH
    "theme": "dark",                # dark | light
    "shelf_shows": "all",           # all | books | fics | audio
    "default_view": "covers",       # covers | spines | list
    "default_sort": "author",
    "hide_sequels_default": False,
    "hide_finished_default": False,
    "openlibrary_enabled": False,   # off: no request ever leaves the machine
    "ao3_enabled": False,           # off: no request ever leaves the machine
    "voice_python": "",             # read aloud (optional): the Python that has kokoro-onnx, soundfile, numpy
    "voice_models": "",             # read aloud: the folder with kokoro-v1.0.onnx and voices-v1.0.bin
    "allowed_types": ["epub", "pdf", "mobi", "azw3", "html", "m4b", "m4a", "mp3", "zip"],
    "max_upload_mb": 500,
    "tailscale_serve": False,       # on: run `tailscale serve` for this port at start (never Funnel)
    "tailscale_https_port": 443,    # the tailnet HTTPS port to serve on
    "access_mode": "owner",         # owner | tailnet | allowlist: who may read
    "owner_login": "",              # Tailscale login of the owner; empty = the first login seen
    "allowlist": [],                # logins that may read in allowlist mode
    "others_can_edit": False,       # off: uploads, edits and settings are owner-only
    "lan_bind": False,              # advanced, hidden: listen on all interfaces instead of 127.0.0.1
    "allowed_hosts": [],            # extra Host names to answer to (a hosted copy's own domain)
    "port": 8150,
    "password_hash": "",            # pbkdf2 hash; empty = no password
    "secret": "",                   # signs session cookies; made on first run
}


class Settings:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir).resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.data_dir / "settings.json"
        self._lock = threading.Lock()
        self.env = {}
        self.values = dict(DEFAULTS)
        if self.path.exists():
            try:
                self.values.update(json.loads(self.path.read_text(encoding="utf-8")))
            except (ValueError, OSError):
                pass
        self.env = env_overrides()
        self.values.update(self.env)
        pw = os.environ.get("BOOKSHELF_PASSWORD")
        if pw and not self.check_password(pw):
            self.set_password(pw)
        if not self.values.get("secret"):
            self.values["secret"] = secrets.token_hex(32)
            self.save()

    def __getitem__(self, k):
        return self.values.get(k, DEFAULTS.get(k))

    def get(self, k, default=None):
        return self.values.get(k, default)

    def save(self):
        with self._lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.values, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)

    def update(self, changes):
        self.values.update(changes)
        self.save()
        self.values.update(self.env)   # the environment still wins

    @property
    def library_dir(self):
        p = Path(self["library_dir"]) if self["library_dir"] else self.data_dir / "library"
        p.mkdir(parents=True, exist_ok=True)
        return p.resolve()

    # ---- the optional password ----
    def set_password(self, pw):
        if not pw:
            self.update({"password_hash": ""})
            return
        salt = secrets.token_hex(16)
        h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), 200000).hex()
        self.update({"password_hash": "pbkdf2$%s$%s" % (salt, h)})

    def check_password(self, pw):
        stored = self["password_hash"]
        if not stored:
            return True
        try:
            _, salt, h = stored.split("$")
        except ValueError:
            return False
        got = hashlib.pbkdf2_hmac("sha256", (pw or "").encode("utf-8"), bytes.fromhex(salt), 200000).hex()
        return hmac.compare_digest(got, h)


def env_overrides(environ=None):
    """Settings from the environment, for hosted copies: BOOKSHELF_<KEY>=value, e.g. BOOKSHELF_SITE_TITLE=Books,
    BOOKSHELF_ACCESS_MODE=tailnet, BOOKSHELF_ALLOWED_HOSTS=books.example.com. JSON values (true, 443, ["a"]) are
    read as JSON; anything else is a string. The password and the secret can't be set this way (use
    BOOKSHELF_PASSWORD, which is hashed)."""
    env = os.environ if environ is None else environ
    out = {}
    for k, default in DEFAULTS.items():
        if k in ("password_hash", "secret"):
            continue
        v = env.get("BOOKSHELF_" + k.upper())
        if v is None:
            continue
        try:
            val = json.loads(v)
        except ValueError:
            val = v
        if isinstance(default, list) and isinstance(val, str):
            val = [x.strip() for x in val.split(",") if x.strip()]
        if isinstance(default, bool) and not isinstance(val, bool):
            val = str(val).lower() in ("1", "true", "yes", "on")
        out[k] = val
    return out


def clean_form(form, current):
    """Settings from the Settings page's form, checked and typed. Unknown keys are ignored."""
    out = {}
    s = lambda k, n=200: str(form.get(k, "")).strip()[:n]
    out["site_title"] = s("site_title", 80) or DEFAULTS["site_title"]
    out["library_dir"] = s("library_dir", 500)
    out["calibre_enabled"] = form.get("calibre_enabled") == "on"
    out["calibre_library"] = s("calibre_library", 500)
    out["calibredb_path"] = s("calibredb_path", 500)
    out["theme"] = "light" if form.get("theme") == "light" else "dark"
    out["shelf_shows"] = form.get("shelf_shows") if form.get("shelf_shows") in ("all", "books", "fics", "audio") else "all"
    out["default_view"] = form.get("default_view") if form.get("default_view") in ("covers", "spines") else "covers"
    out["default_sort"] = form.get("default_sort") if form.get("default_sort") in ("author", "title", "series", "added", "date", "finished") else "author"
    out["hide_sequels_default"] = form.get("hide_sequels_default") == "on"
    out["hide_finished_default"] = form.get("hide_finished_default") == "on"
    out["openlibrary_enabled"] = form.get("openlibrary_enabled") == "on"
    out["ao3_enabled"] = form.get("ao3_enabled") == "on"
    out["voice_python"] = s("voice_python", 500)
    out["voice_models"] = s("voice_models", 500)
    types = form.get("allowed_types") or []
    if isinstance(types, str):
        types = [types]
    out["allowed_types"] = [t for t in ALL_TYPES if t in types]
    try:
        out["max_upload_mb"] = max(1, min(10000, int(form.get("max_upload_mb", current["max_upload_mb"]))))
    except (TypeError, ValueError):
        out["max_upload_mb"] = current["max_upload_mb"]
    out["tailscale_serve"] = form.get("tailscale_serve") == "on"
    try:
        out["tailscale_https_port"] = int(form.get("tailscale_https_port", current["tailscale_https_port"]))
        if out["tailscale_https_port"] not in (443, 8443, 10000):   # the ports tailscale serve accepts for https
            raise ValueError
    except (TypeError, ValueError):
        out["tailscale_https_port"] = current["tailscale_https_port"]
    out["access_mode"] = form.get("access_mode") if form.get("access_mode") in ("owner", "tailnet", "allowlist") else "owner"
    out["owner_login"] = s("owner_login", 200)
    out["allowlist"] = [x.strip() for x in str(form.get("allowlist", "")).replace(",", "\n").splitlines() if x.strip()][:200]
    out["others_can_edit"] = form.get("others_can_edit") == "on"
    try:
        out["port"] = max(1024, min(65535, int(form.get("port", current["port"]))))
    except (TypeError, ValueError):
        out["port"] = current["port"]
    return out
