import hashlib

import pymupdf
import pytest

from conftest import PDF_PASSWORD
from pdfeditor.core.assemble import extract, merge, parse_ranges, split_every, split_ranges
from pdfeditor.core.document import DocumentService
from pdfeditor.core.errors import PdfPasswordRequired, PdfSaveError


def _h(page):
    return hashlib.sha256(page.read_contents()).hexdigest()


def _hashes(path):
    with pymupdf.open(path) as d:
        return [_h(p) for p in d]


@pytest.mark.parametrize("spec,n,exp", [
    ("1-3,5,8-", 10, [0, 1, 2, 4, 7, 8, 9]), ("-2", 5, [0, 1]), (" 4 ", 5, [3]),
    ("3,1", 5, [2, 0]), ("1-1", 1, [0]),
])
def test_parse_ranges_ok(spec, n, exp):
    assert parse_ranges(spec, n) == exp


@pytest.mark.parametrize("spec", ["", "0", "6", "3-2", "a", "1--2", "1,,2", "-", "2-9"])
def test_parse_ranges_invalid(spec):
    with pytest.raises(ValueError):
        parse_ranges(spec, 5)


def _with_toc(tmp_path, n=6):
    d = pymupdf.open()
    for i in range(n):
        d.new_page().insert_text((72, 72), f"Pagina {i + 1}")
    d.set_toc([[1, "Cap 1", 1], [2, "Sec 1.1", 2], [1, "Cap 2", 4], [2, "Sec 2.1", 5]])
    f = tmp_path / "toc.pdf"
    d.save(f)
    return f


def test_merge_identical_content_and_toc(pdf_normal, tmp_path):
    t = _with_toc(tmp_path)
    out = merge([pdf_normal, t], tmp_path / "m.pdf")
    a, b = _hashes(pdf_normal), _hashes(t)
    assert _hashes(out) == a + b
    toc = pymupdf.open(out).get_toc()
    assert [x[1:] for x in toc] == [["Cap 1", len(a) + 1], ["Sec 1.1", len(a) + 2],
                                    ["Cap 2", len(a) + 4], ["Sec 2.1", len(a) + 5]]


def test_extract_keeps_order_and_remaps_toc(tmp_path):
    t = _with_toc(tmp_path)
    out = extract(str(t), "5,4,6", tmp_path / "e.pdf")
    src = _hashes(t)
    assert _hashes(out) == [src[4], src[3], src[5]]
    assert [x[1:] for x in pymupdf.open(out).get_toc()] == [["Cap 2", 2], ["Sec 2.1", 1]]


def test_extract_from_open_service_with_unsaved_changes(pdf_normal, tmp_path):
    svc = DocumentService()
    svc.open(str(pdf_normal))
    svc.rotate_page(0, 90)
    out = extract(svc, "1", tmp_path / "x.pdf")
    assert pymupdf.open(out)[0].rotation == 90
    assert pymupdf.open(pdf_normal)[0].rotation == 0  # el original no cambia


def test_split_ranges_and_every(tmp_path):
    t = _with_toc(tmp_path, 5)
    src = _hashes(t)
    parts = split_ranges(str(t), ["1-2", "3-"], tmp_path / "r")
    assert [_hashes(p) for p in parts] == [src[:2], src[2:]]
    parts = split_every(str(t), 2, tmp_path / "e", stem="doc")
    assert [p.name for p in parts] == ["doc_1.pdf", "doc_2.pdf", "doc_3.pdf"]
    assert [_hashes(p) for p in parts] == [src[0:2], src[2:4], src[4:]]


def test_never_overwrites(pdf_normal, tmp_path):
    t = _with_toc(tmp_path)
    before = t.read_bytes()
    with pytest.raises(PdfSaveError):
        merge([pdf_normal, t], t, overwrite=True)  # nunca sobre un origen
    with pytest.raises(PdfSaveError):
        extract(str(t), "1", t)
    assert t.read_bytes() == before
    dst = tmp_path / "ya.pdf"
    dst.write_bytes(b"x")
    with pytest.raises(PdfSaveError):
        extract(str(t), "1", dst)
    assert dst.read_bytes() == b"x"
    (tmp_path / "s").mkdir()
    (tmp_path / "s" / "parte_2.pdf").write_bytes(b"x")
    with pytest.raises(PdfSaveError):
        split_every(str(t), 3, tmp_path / "s")
    assert not (tmp_path / "s" / "parte_1.pdf").exists()  # no escribe nada a medias


def test_protected_source_needs_password(pdf_protected, pdf_normal, tmp_path):
    with pytest.raises(PdfPasswordRequired):
        merge([pdf_protected, pdf_normal], tmp_path / "p.pdf")
    out = merge([(str(pdf_protected), PDF_PASSWORD), pdf_normal], tmp_path / "p.pdf")
    d = pymupdf.open(out)
    assert not d.needs_pass and d.page_count == (
        pymupdf.open(pdf_normal).page_count + _count(pdf_protected))


def _count(p):
    d = pymupdf.open(p)
    d.authenticate(PDF_PASSWORD)
    return d.page_count


def test_internal_links_kept(tmp_path):
    d = pymupdf.open()
    for _ in range(3):
        d.new_page()
    d[0].insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(10, 10, 50, 50), "page": 2})
    f = tmp_path / "l.pdf"
    d.save(f)
    out = extract(str(f), "1-3", tmp_path / "lo.pdf")
    links = pymupdf.open(out)[0].get_links()
    assert links and links[0]["page"] == 2
