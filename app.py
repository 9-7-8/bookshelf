#!/usr/bin/env python3
# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""Start the library:  python app.py [--data DIR] [--port N] [--tailscale-serve | --no-tailscale]

It listens on 127.0.0.1 only. If Tailscale is installed and logged in, it can put the library on your tailnet with
`tailscale serve` (never Funnel): turn that on in Settings, or pass --tailscale-serve once.
"""
import argparse
import os
import sys
from pathlib import Path

if sys.version_info < (3, 8):
    sys.exit("Python 3.8 or newer is needed.")

from bookshelf import tailscale                     # noqa: E402
from bookshelf.server import App, make_server       # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="A small self-hosted library for books, fics and audiobooks.")
    ap.add_argument("--data", default=os.environ.get("BOOKSHELF_DATA") or str(Path(__file__).resolve().parent / "data"),
                    help="where settings.json, the catalogue and (by default) the library folder live")
    ap.add_argument("--port", type=int, help="port on 127.0.0.1 (default: the one in Settings, 8150)")
    ap.add_argument("--tailscale-serve", action="store_true", help="run tailscale serve for this app now")
    ap.add_argument("--no-tailscale", action="store_true", help="don't check Tailscale at all")
    a = ap.parse_args()

    app = App(a.data)
    s = app.settings
    port = a.port or int(os.environ.get("PORT") or 0) or s["port"]   # PORT: set by some hosts (Cloud Run)
    if a.port and a.port != s["port"]:
        s.update({"port": a.port})
    # 127.0.0.1 unless a hosting config sets HOST (a container behind the provider's own front door)
    host = os.environ.get("HOST") or ("0.0.0.0" if s["lan_bind"] else "127.0.0.1")
    srv = make_server(app, host, port)
    print("%s is running at http://localhost:%d/" % (s["site_title"], port))
    if host not in ("127.0.0.1", "localhost", "::1"):
        print("  Listening on %s (HOST or lan_bind). Requests from other machines need the password;" % host)
        print("  Tailscale identity headers are only believed from 127.0.0.1.")

    if not a.no_tailscale:
        st = tailscale.status()
        if not st["running"]:
            print("  " + st["message"])
        elif a.tailscale_serve or s["tailscale_serve"]:
            try:
                r = tailscale.serve_on(port, s["tailscale_https_port"])
                suffix = "" if s["tailscale_https_port"] == 443 else ":%d" % s["tailscale_https_port"]
                print("  Tailscale %s: https://%s%s/  (your tailnet only; Funnel is never used)" % (r, st["dns"], suffix))
            except (RuntimeError, OSError) as e:
                print("  Tailscale serve didn't start: %s" % e)
        else:
            print("  Tailscale is logged in. To open the library to your tailnet (not the internet), run")
            print("      python app.py --tailscale-serve")
            print("  or turn on \"Serve on my tailnet\" in Settings.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped. (A tailscale serve you turned on keeps pointing here; Settings > Stop serving ends it.)")


if __name__ == "__main__":
    main()
