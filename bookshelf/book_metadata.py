# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""Metadata read from inside the files, and the optional Open Library look-up.

  read_file(path)  -> {fields..., "_cover": (bytes, ext) or None}
    EPUB  the OPF (title, creators, series, description, subjects, publisher, date, ISBN, language) and its cover
    MOBI / AZW3  the EXTH header, the cover record, and the opening text (for an AO3 preface)
    PDF   the document Info dictionary and any AO3 work link
    HTML  an AO3 download's preface, else <title>
  Audio tags are in audiobook_meta.py.

Mirrors the dashboard's book_metadata.epub_meta and book_import._file_meta. Nothing here runs or renders the
file's content; it is only parsed as data.
"""
import json
import re
import struct
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from . import ao3

NS = {"dc": "http://purl.org/dc/elements/1.1/", "opf": "http://www.idpf.org/2007/opf",
      "c": "urn:oasis:names:tc:opendocument:xmlns:container"}
MAX_XML = 4 * 1024 * 1024


def _strip_html(s):
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", s or "")
    s = re.sub(r"<[^>]+>", "", s)
    import html
    s = html.unescape(s)
    return "\n".join(" ".join(l.split()) for l in s.split("\n")).strip()


def _xml(data):
    # ElementTree in the standard library doesn't fetch external entities; refuse DTDs outright anyway
    if b"<!ENTITY" in data[:4096]:
        raise ValueError("XML with entities refused")
    return ET.fromstring(data)


def _image_ext(b):
    if b[:3] == b"\xff\xd8\xff":
        return "jpg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "webp"
    if b[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return ""


def image_ext(b):
    return _image_ext(b or b"")


# ---- EPUB ----
def epub_meta(path):
    out = {}
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        opf_path = ""
        if "META-INF/container.xml" in names:
            c = _xml(z.read("META-INF/container.xml")[:MAX_XML])
            rf = c.find(".//c:rootfile", NS)
            if rf is not None:
                opf_path = rf.get("full-path", "")
        if opf_path not in names:
            opf_path = next((n for n in names if n.endswith(".opf")), "")
        if not opf_path:
            return out
        opf = _xml(z.read(opf_path)[:MAX_XML])
        base = opf_path.rsplit("/", 1)[0] + "/" if "/" in opf_path else ""
        md = opf.find("opf:metadata", NS)
        if md is None:
            md = opf.find(".//{http://www.idpf.org/2007/opf}metadata") or opf
        g = lambda tag: [(e.text or "").strip() for e in md.findall("dc:" + tag, NS) if (e.text or "").strip()]
        out["title"] = (g("title") or [""])[0]
        out["authors"] = g("creator")
        out["description"] = _strip_html((g("description") or [""])[0])
        out["tags"] = g("subject")
        out["publisher"] = (g("publisher") or [""])[0]
        out["pubdate"] = ((g("date") or [""])[0])[:10]
        out["language"] = (g("language") or [""])[0]
        for e in md.findall("dc:identifier", NS):
            v = (e.text or "").strip()
            scheme = (e.get("{http://www.idpf.org/2007/opf}scheme") or "").lower()
            digits = re.sub(r"[^0-9Xx]", "", v.replace("urn:isbn:", ""))
            if (scheme == "isbn" or "isbn" in v.lower() or len(digits) in (10, 13)) and len(digits) in (10, 13) and not out.get("isbn"):
                out["isbn"] = digits
            m = ao3.WORK_RE.search(v)
            wid = m.group(1) if m else ""
            if wid:
                out["work_id"], out["work_url"] = wid, "%s/works/%s" % (ao3.SITE, wid)
        cover_id = ""
        for m in md.iter("{http://www.idpf.org/2007/opf}meta"):
            n, c = m.get("name", ""), m.get("content", "")
            if n == "calibre:series":
                out["series"] = c
            elif n == "calibre:series_index":
                out["series_index"] = c
            elif n == "cover":
                cover_id = c
        # the cover: EPUB 3 "cover-image", else the EPUB 2 <meta name="cover">
        items = opf.findall(".//opf:manifest/opf:item", NS)
        href = ""
        for it in items:
            if "cover-image" in (it.get("properties") or "") or (cover_id and it.get("id") == cover_id):
                href = it.get("href", "")
                break
        if href:
            p = urllib.parse.unquote(_join(base, href))
            if p in names:
                b = z.read(p)
                if _image_ext(b) and len(b) < 20 * 1024 * 1024:
                    out["_cover"] = (b, _image_ext(b))
        # an AO3 download: its preface is the first page or two of the spine
        spine = [i.get("idref") for i in opf.findall(".//opf:spine/opf:itemref", NS)]
        byid = {it.get("id"): it.get("href", "") for it in items}
        for idref in spine[:3]:
            p = urllib.parse.unquote(_join(base, byid.get(idref, "")))
            if p in names:
                got = ao3.parse_preface(z.read(p)[:MAX_XML].decode("utf-8", "replace"))
                if got.get("work_id") or got.get("fandoms"):
                    _merge_fic(out, got)
                    break
    return out


def _join(base, href):
    parts = []
    for seg in (base + href).split("/"):
        if seg == "..":
            if parts:
                parts.pop()
        elif seg and seg != ".":
            parts.append(seg)
    return "/".join(parts)


def _merge_fic(out, got):
    """AO3's preface knows the fic better than the OPF: its fields win, and its tags aren't repeated as subjects."""
    for k, v in got.items():
        if v not in (None, "", []):
            out[k] = v
    fic_tags = {t.lower() for k in ("fandoms", "relationships", "characters", "additional_tags", "warnings", "categories")
                for t in got.get(k, [])} | {str(got.get("rating", "")).lower()}
    out["tags"] = [t for t in out.get("tags", []) if t.lower() not in fic_tags]


# ---- MOBI / AZW3 ----
def _palmdoc(data):
    out, i = bytearray(), 0
    while i < len(data):
        c = data[i]
        i += 1
        if c == 0 or 9 <= c <= 0x7F:
            out.append(c)
        elif 1 <= c <= 8:
            out += data[i:i + c]
            i += c
        elif 0x80 <= c <= 0xBF:
            if i >= len(data):
                break
            pair = (c << 8) | data[i]
            i += 1
            dist, n = (pair & 0x3FFF) >> 3, (pair & 7) + 3
            for _ in range(n):
                if dist == 0 or dist > len(out):
                    break
                out.append(out[-dist])
        else:
            out += b" " + bytes([c ^ 0x80])
        if len(out) > 2 * 1024 * 1024:
            break
    return bytes(out)


def mobi_meta(path):
    data = Path(path).read_bytes()
    if len(data) < 78 or data[60:68] not in (b"BOOKMOBI", b"TEXtREAd"):
        return {}
    n = struct.unpack(">H", data[76:78])[0]
    offs = [struct.unpack(">I", data[78 + 8 * i:82 + 8 * i])[0] for i in range(n)] + [len(data)]
    rec = lambda i: data[offs[i]:offs[i + 1]] if 0 <= i < n else b""
    r0 = rec(0)
    out = {}
    comp, text_count = struct.unpack(">H", r0[0:2])[0], struct.unpack(">H", r0[8:10])[0]
    if r0[16:20] != b"MOBI":
        return out
    hlen = struct.unpack(">I", r0[20:24])[0]
    enc = "utf-8" if struct.unpack(">I", r0[28:32])[0] == 65001 else "cp1252"
    name_off, name_len = struct.unpack(">II", r0[84:92])
    out["title"] = r0[name_off:name_off + name_len].decode(enc, "replace").strip()
    first_img = struct.unpack(">I", r0[108:112])[0] if len(r0) >= 112 else 0
    flags = struct.unpack(">I", r0[128:132])[0] if len(r0) >= 132 else 0
    cover_off = None
    if flags & 0x40:
        e = 16 + hlen
        if r0[e:e + 4] == b"EXTH":
            count = struct.unpack(">I", r0[e + 8:e + 12])[0]
            p = e + 12
            for _ in range(count):
                t, ln = struct.unpack(">II", r0[p:p + 8])
                v = r0[p + 8:p + ln]
                p += ln
                s = v.decode(enc, "replace").strip()
                if t == 100:
                    out.setdefault("authors", []).append(s)
                elif t == 101:
                    out["publisher"] = s
                elif t == 103:
                    out["description"] = _strip_html(s)
                elif t == 104:
                    out["isbn"] = re.sub(r"[^0-9Xx]", "", s)
                elif t == 105:
                    out.setdefault("tags", []).append(s)
                elif t == 106:
                    out["pubdate"] = s[:10]
                elif t == 503:
                    out["title"] = s
                elif t == 524:
                    out["language"] = s
                elif t == 201 and len(v) == 4:
                    cover_off = struct.unpack(">I", v)[0]
    if cover_off is not None and first_img:
        b = rec(first_img + cover_off)
        if _image_ext(b):
            out["_cover"] = (b, _image_ext(b))
    if comp in (1, 2):
        txt = b""
        for i in range(1, min(text_count, 6) + 1):
            r = rec(i)
            txt += _palmdoc(r) if comp == 2 else r
        got = ao3.parse_preface(txt.decode(enc, "replace"))
        if got.get("work_id") or got.get("fandoms"):
            _merge_fic(out, got)
    return out


# ---- PDF ----
def pdf_meta(path):
    data = Path(path).read_bytes()[:30 * 1024 * 1024]
    out = {}

    def lit(key):
        m = re.search(rb"/" + key + rb"\s*\(((?:\\.|[^\\)])*)\)", data)
        if not m:
            return ""
        raw = re.sub(rb"\\(.)", lambda x: x.group(1), m.group(1))
        if raw[:2] == b"\xfe\xff":
            return raw[2:].decode("utf-16-be", "replace").strip()
        return raw.decode("latin-1", "replace").strip()
    out["title"], a = lit(rb"Title"), lit(rb"Author")
    out["authors"] = [x.strip() for x in re.split(r"[;,&]", a) if x.strip()]
    kw = lit(rb"Keywords")
    out["tags"] = [x.strip() for x in kw.split(",") if x.strip()]
    m = re.search(rb"/CreationDate\s*\(D:(\d{4})(\d{2})(\d{2})", data)
    if m:
        out["pubdate"] = "%s-%s-%s" % tuple(x.decode() for x in m.groups())
    m = ao3.WORK_RE.search(data.decode("latin-1", "replace"))
    if m:
        out["work_id"], out["work_url"], out["publisher"] = m.group(1), "%s/works/%s" % (ao3.SITE, m.group(1)), "Archive of Our Own"
    return out


def html_meta(path):
    text = Path(path).read_bytes()[:MAX_XML].decode("utf-8", "replace")
    got = ao3.parse_preface(text)
    if got:
        return got
    m = re.search(r"(?is)<title>(.*?)</title>", text)
    return {"title": _strip_html(m.group(1)) if m else ""}


def read_file(path):
    ext = Path(path).suffix.lower().lstrip(".")
    try:
        if ext == "epub":
            return epub_meta(path)
        if ext in ("mobi", "azw3", "azw"):
            return mobi_meta(path)
        if ext == "pdf":
            return pdf_meta(path)
        if ext in ("html", "htm"):
            return html_meta(path)
    except (zipfile.BadZipFile, ET.ParseError, ValueError, struct.error, KeyError, OSError):
        return {}
    return {}


# ---- Open Library (only when turned on in Settings) ----
OL = "https://openlibrary.org"
OL_UA = "bookshelf-template/0.1 (self-hosted personal library)"


def _ol_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": OL_UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read(2 * 1024 * 1024).decode("utf-8"))


def openlibrary_lookup(title="", authors=None, isbn="", fetch=_ol_json):
    """A proposal of fields from Open Library: by ISBN if there is one, else the best title+author match."""
    doc = None
    if isbn:
        try:
            ed = fetch("%s/isbn/%s.json" % (OL, urllib.parse.quote(isbn)))
            got = {"title": ed.get("title", ""), "publisher": ", ".join(ed.get("publishers", [])[:1]),
                   "pubdate": ed.get("publish_date", ""), "isbn": isbn}
            if ed.get("covers"):
                got["cover_url"] = "https://covers.openlibrary.org/b/id/%d-L.jpg" % ed["covers"][0]
            if ed.get("works"):
                w = fetch(OL + ed["works"][0]["key"] + ".json")
                d = w.get("description")
                got["description"] = d.get("value", "") if isinstance(d, dict) else (d or "")
                got["tags"] = (w.get("subjects") or [])[:12]
            return {k: v for k, v in got.items() if v}
        except Exception:
            pass
    q = {"title": title, "limit": 1, "fields": "title,author_name,first_publish_year,publisher,isbn,subject,cover_i,language,key"}
    if authors:
        q["author"] = authors[0]
    res = fetch("%s/search.json?%s" % (OL, urllib.parse.urlencode(q)))
    docs = res.get("docs") or []
    if not docs:
        return {}
    doc = docs[0]
    got = {"title": doc.get("title", ""), "authors": doc.get("author_name", [])[:4],
           "pubdate": str(doc.get("first_publish_year", "") or ""), "publisher": (doc.get("publisher") or [""])[0],
           "isbn": next((i for i in doc.get("isbn", []) if len(i) == 13), ""), "tags": (doc.get("subject") or [])[:12],
           "language": (doc.get("language") or [""])[0]}
    if doc.get("cover_i"):
        got["cover_url"] = "https://covers.openlibrary.org/b/id/%d-L.jpg" % doc["cover_i"]
    if doc.get("key"):
        try:
            w = fetch(OL + doc["key"] + ".json")
            d = w.get("description")
            got["description"] = d.get("value", "") if isinstance(d, dict) else (d or "")
        except Exception:
            pass
    return {k: v for k, v in got.items() if v}


def fetch_cover(url):
    """Only Open Library's own cover host is ever fetched."""
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or u.hostname != "covers.openlibrary.org":
        raise ValueError("Covers are only fetched from covers.openlibrary.org")
    req = urllib.request.Request(url, headers={"User-Agent": OL_UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        b = r.read(15 * 1024 * 1024)
    if not _image_ext(b) or len(b) < 1000:   # Open Library answers a 1x1 picture when it has none
        raise ValueError("No cover there")
    return b, _image_ext(b)
