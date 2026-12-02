import socket

import pymupdf
import pytest

from conftest import SCAN_TEXT
from pdfeditor.core.document import DocumentService
from pdfeditor.core.ocr import ocr_pages, ocr_words, page_needs_ocr, replace_ocr_word


@pytest.fixture
def no_net(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("acceso a red durante OCR")
    monkeypatch.setattr(socket, "socket", boom)
    monkeypatch.setattr(socket, "create_connection", boom)


def _pix(svc):
    r = svc.render_page(0, 1.0)
    return r.width, r.height, r.stride, bytes(r.samples)


def test_ocr_makes_searchable_and_undo(pdf_scanned_text, no_net):
    svc = DocumentService()
    svc.open(str(pdf_scanned_text))
    before = _pix(svc)
    assert page_needs_ocr(svc, 0)
    assert ocr_pages(svc) > 5
    words = {w.text for w in ocr_words(svc, 0)}
    for line in SCAN_TEXT:
        for w in line.split():
            assert w in words
    assert _pix(svc) == before  # capa invisible: la imagen no cambia
    assert not page_needs_ocr(svc, 0)
    assert ocr_pages(svc) == 0  # no repite OCR
    svc.undo()
    assert page_needs_ocr(svc, 0)


def test_replace_ocr_word(pdf_scanned_text, no_net, tmp_path):
    svc = DocumentService()
    svc.open(str(pdf_scanned_text))
    ocr_pages(svc)
    ref = _pix(svc)
    w = next(x for x in ocr_words(svc, 0) if x.text == "150")
    replace_ocr_word(svc, w, "200")
    texts = [x.text for x in ocr_words(svc, 0)]
    assert "200" in texts and "150" not in texts
    width, height, stride, s = _pix(svc)
    r = pymupdf.Rect(w.bbox) + (-4, -4, 40, 4)
    diff = [(i % stride // 3, i // stride) for i in range(0, len(s), 3)
            if s[i:i + 3] != ref[3][i:i + 3]]
    assert diff and all(r.contains(pymupdf.Point(x, y)) for x, y in diff)
    out = tmp_path / "o.pdf"
    svc.save_as(str(out))
    svc.undo()
    assert _pix(svc) == ref
    d = pymupdf.open(out)
    assert d[0].search_for("200") and not d[0].search_for("150")


def test_ocr_rotated_page(pdf_scanned_text, tmp_path, no_net):
    d = pymupdf.open(pdf_scanned_text)
    d[0].set_rotation(90)
    f = tmp_path / "rot.pdf"
    d.save(f)
    svc = DocumentService()
    svc.open(str(f))
    ocr_pages(svc)
    assert "Factura" in {w.text for w in ocr_words(svc, 0)}
    w = next(x for x in ocr_words(svc, 0) if x.text == "150")
    replace_ocr_word(svc, w, "200")
    pg = svc._require()[0]
    assert pg.rotation == 90 and pg.search_for("200") and not pg.search_for("150")


def test_multi_page_single_undo_progress_cancel(pdf_scanned_text, tmp_path, no_net):
    from pdfeditor.core.ocr import OcrCancelled
    d = pymupdf.open(pdf_scanned_text)
    d.insert_pdf(pymupdf.open(pdf_scanned_text))
    f = tmp_path / "two.pdf"
    d.save(f)
    svc = DocumentService()
    svc.open(str(f))
    calls = []
    with pytest.raises(OcrCancelled):
        ocr_pages(svc, cancel=lambda: len(calls) >= 1, progress=lambda a, b: calls.append(a))
    assert page_needs_ocr(svc, 0) and page_needs_ocr(svc, 1) and not svc.can_undo
    calls.clear()
    ocr_pages(svc, progress=lambda a, b: calls.append((a, b)))
    assert calls == [(1, 2), (2, 2)]
    svc.undo()
    assert page_needs_ocr(svc, 0) and page_needs_ocr(svc, 1) and not svc.can_undo
    svc.redo()
    assert not page_needs_ocr(svc, 0) and not page_needs_ocr(svc, 1)


def test_textspan_ocr_flag_after_reopen(pdf_scanned_text, tmp_path):
    from pdfeditor.core.text import extract_spans
    svc = DocumentService()
    svc.open(str(pdf_scanned_text))
    ocr_pages(svc)
    out = tmp_path / "ocr.pdf"
    svc.save_as(str(out))
    d = pymupdf.open()  # PDF "de otro programa": texto visible + invisible
    p = d.new_page()
    p.insert_text((72, 72), "visible")
    p.insert_text((72, 100), "oculto", render_mode=3)
    other = tmp_path / "other.pdf"
    d.save(other)
    s2 = DocumentService()
    s2.open(str(out))
    spans = extract_spans(s2, 0)
    assert spans and all(s.ocr for s in spans)
    s2.open(str(other))
    flags = {s.text: s.ocr for s in extract_spans(s2, 0)}
    assert flags == {"visible": False, "oculto": True}
