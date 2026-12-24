# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""Fan fiction from the Archive of Our Own (AO3): its metadata, read from the downloaded file, and an optional,
polite look-up of one public work page.

The files AO3 makes (EPUB, AZW3, MOBI, PDF, HTML) start with a preface: a list of tags (Rating, Archive Warning,
Category, Fandom, Relationship, Character, Additional Tags, Language, Series, Stats), then the title, the byline and
the summary. `parse_preface(html)` turns that into fields; `parse_work_page(html)` does the same for the work's page
on the site.

The online part (`lookup`) is off unless the user turns it on in Settings. When on, it:
  * fetches only the one work page asked for, one request at a time, several seconds apart;
  * sends a plain descriptive User-Agent and no cookies, never logs in;
  * reads robots.txt first and obeys it;
  * says so when a work is restricted to logged-in users, and leaves the file's own metadata alone.
"""
import html as htmllib
import re
import threading
import time
import urllib.error
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser

SITE = "https://archiveofourown.org"
USER_AGENT = "bookshelf-template/0.1 (self-hosted personal library; one work page at a time)"
MIN_GAP = 5.0          # seconds between requests to the site
WORK_RE = re.compile(r"archiveofourown\.org/works/(\d+)")
_lock = threading.Lock()
_last = [0.0]
_robots = {}

LABELS = {   # preface label -> field
    "rating": "rating", "archive warning": "warnings", "archive warnings": "warnings", "category": "categories",
    "categories": "categories", "fandom": "fandoms", "fandoms": "fandoms", "relationship": "relationships",
    "relationships": "relationships", "character": "characters", "characters": "characters",
    "additional tags": "additional_tags", "language": "language", "series": "series", "stats": "stats",
    "collections": "collections",
}
LISTS = {"warnings", "categories", "fandoms", "relationships", "characters", "additional_tags", "collections"}


class _Tree(HTMLParser):
    """A tiny element tree: enough to find the preface's <dt>/<dd> pairs and classed elements."""

    VOID = {"br", "img", "hr", "meta", "link", "input", "wbr", "col", "area", "base", "source"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = {"tag": "root", "attrs": {}, "kids": [], "parent": None}
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        el = {"tag": tag, "attrs": dict(attrs), "kids": [], "parent": self.cur}
        self.cur["kids"].append(el)
        if tag not in self.VOID:
            self.cur = el

    def handle_startendtag(self, tag, attrs):
        self.cur["kids"].append({"tag": tag, "attrs": dict(attrs), "kids": [], "parent": self.cur})

    def handle_endtag(self, tag):
        el = self.cur
        while el is not self.root and el["tag"] != tag:
            el = el["parent"]
        if el is not self.root:
            self.cur = el["parent"]

    def handle_data(self, data):
        self.cur["kids"].append(data)


def _tree(html):
    t = _Tree()
    try:
        t.feed(html or "")
        t.close()
    except Exception:   # malformed HTML: use what was read
        pass
    return t.root


def _walk(el):
    for k in el["kids"]:
        if isinstance(k, dict):
            yield k
            yield from _walk(k)


def _text(el, sep=" "):
    out = []

    def go(e):
        for k in e["kids"]:
            if isinstance(k, str):
                out.append(k)
            else:
                if k["tag"] in ("br", "p", "div", "li") and sep == "\n":
                    out.append("\n")
                go(k)
                if k["tag"] in ("p", "div") and sep == "\n":
                    out.append("\n")
    go(el)
    s = "".join(out)
    if sep == "\n":
        return "\n".join(x for x in (" ".join(l.split()) for l in s.split("\n")) if x)
    return " ".join(s.split())


def _links(el):
    return [" ".join(_text(a).split()) for a in _walk(el) if a["tag"] == "a" and _text(a).strip()]


def _classes(el):
    return set((el["attrs"].get("class") or "").split())


def _stats(text, out):
    for key, pat in (("published", r"Published:\s*(\d{4}-\d{2}-\d{2})"), ("updated", r"(?:Updated|Completed):\s*(\d{4}-\d{2}-\d{2})"),
                     ("words", r"Words:\s*([\d,]+)"), ("chapters", r"Chapters:\s*(\d+\s*/\s*(?:\d+|\?))")):
        m = re.search(pat, text)
        if m:
            out[key] = m.group(1).replace(" ", "") if key == "chapters" else m.group(1)
    if "words" in out:
        out["words"] = int(out["words"].replace(",", ""))
    if "chapters" in out:
        done, _, total = out["chapters"].partition("/")
        out["status"] = "Complete" if total != "?" and done == total else "Work in progress"
    if re.search(r"Completed:\s*\d{4}", text):
        out["status"] = "Complete"


def _series(text, out):
    m = re.search(r"Part\s+(\d+)\s+of\s+(?:the\s+)?(.+?)(?:\s+series)?\s*$", text.strip(), re.I)
    if m:
        out["series_index"], out["series"] = int(m.group(1)), m.group(2).strip()


def _authors(byline_el):
    """Pseuds from the byline: "pseud (user)" when they differ; orphan_account and Anonymous are kept as written."""
    names = []
    for a in _walk(byline_el):
        if a["tag"] != "a":
            continue
        href, name = a["attrs"].get("href") or "", _text(a)
        m = re.search(r"/users/([^/]+)/pseuds/([^/?#]+)", href)
        if m and m.group(1) != m.group(2):
            name = "%s (%s)" % (htmllib.unescape(m.group(2)), htmllib.unescape(m.group(1)))
        if name and name not in names:
            names.append(name)
    if not names:
        t = re.sub(r"^\s*by\s+", "", _text(byline_el), flags=re.I).strip()
        names = [x.strip() for x in re.split(r",| and ", t) if x.strip()]
    return names


def parse_preface(html):
    """Fields from an AO3 download's preface (EPUB/MOBI/AZW3 text, or the HTML download). {} when it isn't one."""
    if "archiveofourown.org" not in (html or "") and "Archive of Our Own" not in (html or ""):
        return {}
    root, out = _tree(html), {}
    m = WORK_RE.search(html)
    if m:
        out["work_id"], out["work_url"] = m.group(1), "%s/works/%s" % (SITE, m.group(1))
    for dl in (e for e in _walk(root) if e["tag"] == "dl"):
        label = None
        for k in dl["kids"]:
            if not isinstance(k, dict):
                continue
            if k["tag"] == "dt":
                label = LABELS.get(_text(k).rstrip(":").strip().lower())
            elif k["tag"] == "dd" and label:
                if label in LISTS:
                    vals = _links(k) or [x.strip() for x in _text(k).split(",") if x.strip()]
                    out.setdefault(label, [])
                    out[label] += [v for v in vals if v not in out[label]]
                elif label == "stats":
                    _stats(_text(k), out)
                elif label == "series":
                    _series(_text(k), out)
                else:
                    out[label] = _text(k)
                label = None
    for e in _walk(root):
        c = _classes(e)
        if e["tag"] == "h1" and "title" not in out:
            out["title"] = _text(e)
        elif "byline" in c and "authors" not in out:
            out["authors"] = _authors(e)
        elif e["tag"] == "blockquote" and "userstuff" in c and "description" not in out:
            prev = _prev_text(e)
            if "summary" in prev.lower():
                out["description"] = _text(e, "\n")
    if "rating" in out and isinstance(out["rating"], list):
        out["rating"] = ", ".join(out["rating"])
    if out.get("published"):
        out["pubdate"] = out.pop("published")
    out.setdefault("publisher", "Archive of Our Own")
    return out


def _prev_text(el):
    sib = el["parent"]["kids"]
    i = sib.index(el)
    for k in reversed(sib[:i]):
        t = k if isinstance(k, str) else _text(k)
        if t.strip():
            return t
    return ""


def parse_work_page(html):
    """Fields from a work's page on the site. {"restricted": True} for a logged-in-only work."""
    if re.search(r"This work is only available to registered users|users/login\?restricted=true", html or "", re.I):
        return {"restricted": True}
    root, out = _tree(html), {}
    cls_map = {"rating": "rating", "warning": "warnings", "category": "categories", "fandom": "fandoms",
               "relationship": "relationships", "character": "characters", "freeform": "additional_tags"}
    for dd in (e for e in _walk(root) if e["tag"] == "dd"):
        c = _classes(dd)
        for k, f in cls_map.items():
            if k in c and "tags" in c:
                vals = _links(dd)
                out[f] = ", ".join(vals) if f == "rating" else vals
        if "language" in c:
            out["language"] = _text(dd)
        if "series" in c:
            for span in _walk(dd):
                if "position" in _classes(span):
                    _series(_text(span), out)
                    break
        for k in ("published", "status", "words", "chapters"):
            if k in c and "stats" not in c:
                v = _text(dd)
                if k == "published":
                    out["pubdate"] = v
                elif k == "status":
                    out["updated"] = v
                elif k == "words":
                    out["words"] = int(v.replace(",", "") or 0)
                else:
                    out["chapters"] = v.replace(" ", "")
                    done, _, total = out["chapters"].partition("/")
                    out["status"] = "Complete" if total != "?" and done == total else "Work in progress"
    for e in _walk(root):
        c = _classes(e)
        if e["tag"] == "h2" and "title" in c and "title" not in out:
            out["title"] = _text(e)
        elif e["tag"] == "h3" and "byline" in c and "authors" not in out:
            out["authors"] = _authors(e)
        elif "summary" in c and "module" in c and "description" not in out:
            for b in _walk(e):
                if b["tag"] == "blockquote":
                    out["description"] = _text(b, "\n")
                    break
    if out:
        out["publisher"] = "Archive of Our Own"
    return out


def work_id_of(text):
    """A work id from a URL, a bare number, or text that mentions one."""
    s = str(text or "").strip()
    if s.isdigit():
        return s
    m = WORK_RE.search(s)
    return m.group(1) if m else ""


# ---- online, polite, off by default ----
class LookupError_(Exception):
    pass


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    # a fresh opener with no cookie handler: nothing is stored, nothing is sent
    opener = urllib.request.build_opener(urllib.request.HTTPRedirectHandler())
    with _lock:
        wait = _last[0] + MIN_GAP - time.time()
        if wait > 0:
            time.sleep(wait)
        try:
            with opener.open(req, timeout=timeout) as r:
                return r.geturl(), r.read(5 * 1024 * 1024).decode("utf-8", "replace")
        finally:
            _last[0] = time.time()


def _allowed(url, fetch=_get):
    rp = _robots.get(SITE)
    if rp is None or time.time() - rp[1] > 86400:
        p = urllib.robotparser.RobotFileParser()
        try:
            _, txt = fetch(SITE + "/robots.txt")
            p.parse(txt.splitlines())
        except (urllib.error.URLError, OSError):
            raise LookupError_("Could not read the site's robots.txt, so nothing was fetched.")
        rp = _robots[SITE] = (p, time.time())
    return rp[0].can_fetch(USER_AGENT, url)


def lookup(work, fetch=_get):
    """Fetch one public work page and parse it. Raises LookupError_ with a plain message on any refusal."""
    wid = work_id_of(work)
    if not wid:
        raise LookupError_("That isn't an AO3 work link or id.")
    url = "%s/works/%s" % (SITE, wid)
    if not _allowed(url, fetch):
        raise LookupError_("The site's robots.txt doesn't allow fetching that page, so nothing was fetched.")
    try:
        final, html = fetch(url)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise LookupError_("No work %s on AO3 (deleted, or never there)." % wid)
        if e.code == 429:
            raise LookupError_("AO3 asked us to slow down. Try again in a few minutes.")
        raise LookupError_("AO3 answered %d." % e.code)
    except (urllib.error.URLError, OSError) as e:
        raise LookupError_("Could not reach AO3: %s" % getattr(e, "reason", e))
    if "/users/login" in final:
        return {"restricted": True, "work_id": wid}
    if re.search(r"adult content|This work could have adult content", html, re.I) and "work meta group" not in html:
        raise LookupError_("AO3 shows an adult-content notice before this work; open it in your browser instead. "
                           "The file's own metadata is kept.")
    got = parse_work_page(html)
    got["work_id"], got["work_url"] = wid, url
    return got


def check_update(rec, fetch=_get):
    """For a work in progress: re-read its one page and report the chapter count. Returns a dict for the UI."""
    got = lookup(rec.get("work_id") or rec.get("work_url"), fetch)
    if got.get("restricted"):
        return {"restricted": True, "message": "This work is restricted to logged-in users; nothing was changed."}
    old, new = rec.get("chapters") or "", got.get("chapters") or ""
    n = lambda s: int(s.split("/")[0]) if s.split("/")[0].isdigit() else 0
    return {"old": old, "new": new, "status": got.get("status", ""), "updated": got.get("updated", ""),
            "newer": n(new) > n(old), "fields": got,
            "message": ("New chapters: %s, was %s." % (new, old)) if n(new) > n(old) else "No new chapters (%s)." % (new or old)}
