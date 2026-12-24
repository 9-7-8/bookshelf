# bookshelf-template. SPDX-License-Identifier: GPL-3.0-or-later. See LICENSE.
"""Tiny made-up files for the tests: an EPUB, an AO3-style EPUB, an MP3 with ID3 tags, an M4B with iTunes atoms."""
import io
import struct
import zipfile
from pathlib import Path

FIX = Path(__file__).resolve().parent / "fixtures"
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82")


def epub(title="A Test Book", author="Ada Example", series="", index="", extra_preface=None, cover=True):
    b = io.BytesIO()
    meta = ("<dc:title>%s</dc:title><dc:creator>%s</dc:creator><dc:language>en</dc:language>"
            "<dc:description>&lt;p&gt;A short description.&lt;/p&gt;</dc:description><dc:subject>Testing</dc:subject>"
            "<dc:publisher>Example Press</dc:publisher><dc:date>1901-02-03</dc:date>"
            "<dc:identifier opf:scheme=\"ISBN\">9780000000002</dc:identifier>" % (title, author))
    if series:
        meta += '<meta name="calibre:series" content="%s"/><meta name="calibre:series_index" content="%s"/>' % (series, index)
    if cover:
        meta += '<meta name="cover" content="cov"/>'
    opf = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" xmlns:opf="http://www.idpf.org/2007/opf" version="2.0">'
           '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">%s</metadata><manifest>'
           '<item id="pre" href="pre.xhtml" media-type="application/xhtml+xml"/>'
           '<item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/>'
           '<item id="cov" href="cover.png" media-type="image/png"/></manifest>'
           '<spine><itemref idref="pre"/><itemref idref="c1"/></spine></package>' % meta)
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf", opf)
        z.writestr("OEBPS/pre.xhtml", extra_preface or "<html xmlns='http://www.w3.org/1999/xhtml'><body><p>Title page</p></body></html>")
        z.writestr("OEBPS/c1.xhtml", "<html xmlns='http://www.w3.org/1999/xhtml'><body><p>Chapter one.</p><script>alert(1)</script></body></html>")
        if cover:
            z.writestr("OEBPS/cover.png", PNG)
    return b.getvalue()


def ao3_epub(title="The Lighthouse Ledger"):
    return epub(title=title, author="quillpseud", cover=False,
                extra_preface=(FIX / "ao3_preface.html").read_text(encoding="utf-8").replace(
                    "<h1>The Lighthouse Ledger</h1>", "<h1>%s</h1>" % title))


def _frame(fid, body):
    return fid.encode() + struct.pack(">I", len(body)) + b"\x00\x00" + body


def mp3(title="Sample Audiobook", artist="Ada Example", album=None):
    frames = _frame("TIT2", b"\x03" + title.encode()) + _frame("TPE1", b"\x03" + artist.encode())
    if album:
        frames += _frame("TALB", b"\x03" + album.encode())
    frames += _frame("APIC", b"\x00image/png\x00\x03\x00" + PNG)
    size = len(frames)
    ss = bytes([(size >> 21) & 0x7F, (size >> 14) & 0x7F, (size >> 7) & 0x7F, size & 0x7F])
    hdr = b"ID3\x03\x00\x00" + ss
    frame = b"\xff\xfb\x90\x00" + b"\x00" * 413   # one 128 kbit/s MPEG-1 layer 3 frame of silence-ish bytes
    return hdr + frames + frame * 40


def _atom(t, body):
    return struct.pack(">I", 8 + len(body)) + t + body


def m4b(title="Sample Listen (Example Saga, Book 2)", artist="Ada Example"):
    data = lambda v, kind=1: _atom(b"data", struct.pack(">II", kind, 0) + v)
    ilst = _atom(b"ilst", _atom(b"\xa9nam", data(title.encode())) + _atom(b"\xa9ART", data(artist.encode())) +
                 _atom(b"\xa9day", data(b"2001")) + _atom(b"covr", data(PNG, 14)))
    meta = _atom(b"meta", b"\x00\x00\x00\x00" + _atom(b"hdlr", b"\x00" * 25) + ilst)
    mvhd = _atom(b"mvhd", b"\x00\x00\x00\x00" + struct.pack(">IIII", 0, 0, 1000, 3600 * 1000) + b"\x00" * 80)
    moov = _atom(b"moov", mvhd + _atom(b"udta", meta))
    return _atom(b"ftyp", b"M4B \x00\x00\x00\x00M4B mp42") + moov + _atom(b"mdat", b"\x00" * 64)
