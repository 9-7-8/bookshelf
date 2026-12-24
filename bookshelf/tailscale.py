# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""Reaching the library over Tailscale, and who is asking.

The app itself only ever listens on 127.0.0.1. `tailscale serve` (never Funnel, which would put it on the public
internet) proxies https://<machine>.<tailnet>.ts.net to it, and adds the Tailscale-User-Login and
Tailscale-User-Name headers naming the tailnet user. Those headers are believed only on connections from the local
machine (where serve connects from), never from anything else.

Mirrors the dashboard, which also runs behind its own tailscale serve.
"""
import ipaddress
import json
import os
import shutil
import subprocess

WIN_DEFAULT = r"C:\Program Files\Tailscale\tailscale.exe"
MAC_DEFAULT = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"


def exe():
    if os.environ.get("BOOKSHELF_NO_TAILSCALE"):   # tests, and anyone who wants it never asked
        return ""
    p = shutil.which("tailscale")
    if p:
        return p
    for c in (WIN_DEFAULT, MAC_DEFAULT):
        if os.path.isfile(c):
            return c
    return ""


def _run(args, run=subprocess.run, timeout=20):
    x = exe()
    if not x:
        raise FileNotFoundError("tailscale isn't installed")
    return run([x] + args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)


def status(run=subprocess.run):
    """{"installed", "running", "dns" (machine.tailnet.ts.net or ""), "message"}."""
    if not exe() and run is subprocess.run:
        return {"installed": False, "running": False, "dns": "",
                "message": "Tailscale isn't installed. Get it from https://tailscale.com/download, log in, "
                           "then restart this app. Until then it works on this computer at localhost."}
    try:
        r = _run(["status", "--json"], run)
        st = json.loads(r.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return {"installed": True, "running": False, "dns": "", "message": "Couldn't ask Tailscale: %s" % e}
    running = st.get("BackendState") == "Running"
    dns = ((st.get("Self") or {}).get("DNSName") or "").rstrip(".")
    msg = "" if running else "Tailscale is installed but not logged in (run `tailscale up`). It still works at localhost."
    return {"installed": True, "running": running, "dns": dns if running else "", "message": msg}


def serve_status(run=subprocess.run):
    try:
        r = _run(["serve", "status", "--json"], run)
        return json.loads(r.stdout or "{}") or {}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def serving_target(sv, https_port):
    """What tailscale serve sends https:<port>/ to, or ""."""
    for host, cfg in (sv.get("Web") or {}).items():
        if host.endswith(":%d" % https_port):
            h = ((cfg.get("Handlers") or {}).get("/") or {})
            return h.get("Proxy", "")
    return ""


def serve_on(port, https_port=443, run=subprocess.run):
    """Serve http://127.0.0.1:<port> on the tailnet at https:<https_port>. Refuses to replace another service."""
    want = "http://127.0.0.1:%d" % port
    cur = serving_target(serve_status(run), https_port)
    if cur and cur.rstrip("/") != want:
        raise RuntimeError("Tailscale already serves something else on https port %d (%s). Pick another port in "
                           "Settings (8443 or 10000), or stop that one first." % (https_port, cur))
    if cur:
        return "already serving"
    r = _run(["serve", "--bg", "--https=%d" % https_port, want], run)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[-400:])
    return "serving"


def serve_off(https_port=443, run=subprocess.run):
    """Stop only this app's serve (that https port), leaving any other serve config alone."""
    r = _run(["serve", "--https=%d" % https_port, "off"], run)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[-400:])
    return "stopped"


# ---- who is asking ----
def is_local(addr):
    try:
        return ipaddress.ip_address(addr.split("%")[0]).is_loopback
    except ValueError:
        return False


LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")


def host_name(host):
    h = (host or "").strip().lower()
    if h.startswith("["):
        return h.split("]")[0] + "]"
    return h.rsplit(":", 1)[0] if ":" in h else h


def identity(peer, headers):
    """("local", None)  a browser on this computer (Host is localhost)
       ("tailnet", login, name)  through tailscale serve, from a tailnet user
       ("tagged", None)  through tailscale serve with no user headers (a tagged device)
       ("anon", None)  any other peer (only possible with the hidden LAN bind): the headers are ignored"""
    host = host_name(headers.get("Host"))
    if is_local(peer):
        login = (headers.get("Tailscale-User-Login") or "").strip()
        if login:
            return ("tailnet", login, (headers.get("Tailscale-User-Name") or "").strip())
        if host in LOCAL_HOSTS:
            return ("local", None, "")
        return ("tagged", None, "")      # through serve, but no user: a tagged device
    return ("anon", None, "")


def allowed_host(host, lan_bind=False, extra=()):
    """Refuse other Host names (a DNS-rebinding page would send its own)."""
    h = host_name(host)
    return lan_bind or h in LOCAL_HOSTS or h.endswith(".ts.net") or h in {x.lower() for x in extra}


def role(settings, ident, password_ok=False):
    """"owner" (may edit, upload, change settings), "reader", or None (no access)."""
    kind, login = ident[0], ident[1]
    if kind == "local":
        return "owner" if (not settings["password_hash"] or password_ok) else None
    if kind == "tailnet":
        owner = settings["owner_login"]
        if not owner:                     # the first login seen becomes the owner
            settings.update({"owner_login": login})
            owner = login
        if login.lower() == owner.lower():
            return "owner"
        mode = settings["access_mode"]
        allowed = mode == "tailnet" or (mode == "allowlist" and login.lower() in {x.lower() for x in settings["allowlist"]})
        if not allowed:
            return None
        return "owner" if settings["others_can_edit"] else "reader"
    if password_ok:                       # the password, when one is set, lets anyone in as the owner
        return "owner"
    if kind == "tagged" and settings["access_mode"] == "tailnet":
        return "reader"
    return None
