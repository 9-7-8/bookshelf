#!/bin/sh
# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
# Start Tailscale (userspace), serve the app on the tailnet (never Funnel), then run the app on 127.0.0.1.
set -eu
: "${TS_AUTHKEY:?Set the TS_AUTHKEY secret (a Tailscale auth key) in your host's secret store}"
mkdir -p "${TS_STATE_DIR:-/data/tailscale}"
tailscaled --tun=userspace-networking --state="${TS_STATE_DIR:-/data/tailscale}/tailscaled.state" \
  --socket=/tmp/tailscaled.sock &
sleep 2
tailscale --socket=/tmp/tailscaled.sock up --authkey="$TS_AUTHKEY" --hostname="${TS_HOSTNAME:-my-bookshelf}"
tailscale --socket=/tmp/tailscaled.sock serve --bg --https=443 "http://127.0.0.1:${PORT:-8150}"
unset TS_AUTHKEY
exec python app.py --no-tailscale
