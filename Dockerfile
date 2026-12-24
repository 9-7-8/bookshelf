# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
# A small image: the standard library only, a non-root user, all state in one volume (/data). No secrets in here:
# a password, a Tailscale auth key or anything else private is given at run time, never baked in.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BOOKSHELF_DATA=/data \
    PORT=8150

RUN useradd --create-home --uid 10001 bookshelf \
 && mkdir -p /data && chown bookshelf:bookshelf /data

WORKDIR /app
COPY --chown=bookshelf:bookshelf app.py fetch_samples.py LICENSE README.md ./
COPY --chown=bookshelf:bookshelf bookshelf ./bookshelf
COPY --chown=bookshelf:bookshelf static ./static

USER bookshelf
VOLUME ["/data"]
EXPOSE 8150

# 127.0.0.1 by default: a Tailscale sidecar in the same network namespace reaches it there. A hosting config that
# puts the provider's own front door in front sets HOST=0.0.0.0 (and then BOOKSHELF_PASSWORD is required).
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('PORT','8150'), timeout=4)" || exit 1

CMD ["python", "app.py", "--no-tailscale"]
