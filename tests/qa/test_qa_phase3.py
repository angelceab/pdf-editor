"""T-206B: QA transversal de fase 3 con las fixtures de fase 3 (sintéticas)."""
from __future__ import annotations

import hashlib

import pymupdf
import pytest

from conftest import TOC, WORD_PARAS, WORD_TABLE
from pdfeditor.core.assemble import extract, merge, split_every, split_ranges
from pdfeditor.core.export import compress, export_images
from pdfeditor.core.export_docx import export_docx


def _render(path, i, dpi=72):
    with pymupdf.open(path) as d:
        return hashlib.sha256(d[i].get_pixmap(dpi=dpi).samples).hexdigest()


def _pages(paths):
    out = []
    for p in paths:
        with pymupdf.open(p) as d:
            out += [(str(p), i) for i in range(d.page_count)]
    return out


def test_merge_keeps_every_page_size_and_rotation(pdf_merge_set, tmp_path):
    dst = merge(pdf_merge_set, tmp_path / "unido.pdf")
    src_pages = _pages(pdf_merge_set)
    with pymupdf.open(dst) as d:
        assert d.page_count == len(src_pages) == 6
        assert [p.rotation for p in d] == [0, 0, 0, 0, 0, 90]
    for k, (path, i) in enumerate(src_pages):
        assert _render(dst, k) == _render(path, i)


def test_extract_keeps_bookmarks_and_links(pdf_bookmarks, tmp_path):
    dst = extract(pdf_bookmarks, "1-5", tmp_path / "ext.pdf")
    with pymupdf.open(dst) as d:
        assert d.page_count == 5
        assert [t[1] for t in d.get_toc()] == [t[1] for t in TOC if t[2] <= 5]
        links = d[0].get_links()
        assert links and links[0]["page"] == 4


def test_split_covers_all_pages_once(pdf_bookmarks, tmp_path):
    parts = split_every(pdf_bookmarks, 4, tmp_path / "a")
    assert len(parts) == 2 and len(_pages(parts)) == 6
    parts = split_ranges(pdf_bookmarks, ["1-2", "3-"], tmp_path / "b")
    for k, (path, i) in enumerate(_pages(parts)):
        assert _render(path, i) == _render(pdf_bookmarks, k)


def test_compress_levels_on_photos(pdf_photos, tmp_path):
    original = pdf_photos.read_bytes()
    r0 = compress(pdf_photos, tmp_path / "sp.pdf", "sin_perdida")
    for i in range(3):
        assert _render(r0.path, i) == _render(pdf_photos, i)
    sizes = []
    for lvl in ("media", "fuerte"):
        r = compress(pdf_photos, tmp_path / f"{lvl}.pdf", lvl)
        assert r.after < r.before and r.saved_pct > 0
        with pymupdf.open(r.path) as d:
            assert d.page_count == 3 and "Foto 1" in d[0].get_text()
        sizes.append(r.after)
    assert sizes[1] <= sizes[0]
    assert pdf_photos.read_bytes() == original


@pytest.mark.parametrize("fmt", ["png", "jpg"])
def test_export_images_dimensions(pdf_merge_set, tmp_path, fmt):
    files = export_images(pdf_merge_set[1], tmp_path / fmt, fmt=fmt, dpi=100)
    assert len(files) == 2
    pix = pymupdf.Pixmap(str(files[0]))
    assert (pix.width, pix.height) == (1100, 850)  # carta horizontal a 100 ppp


def test_export_docx_text_and_table(pdf_word_layout, tmp_path):
    from docx import Document
    dst = export_docx(pdf_word_layout, tmp_path / "w.docx")
    d = Document(dst)
    text = " ".join(p.text for p in d.paragraphs)
    for para in WORD_PARAS:
        assert para in text
    tables = [[[c.text.strip() for c in r.cells] for r in t.rows] for t in d.tables]
    assert WORD_TABLE in tables
    assert len(d.inline_shapes) == 1
