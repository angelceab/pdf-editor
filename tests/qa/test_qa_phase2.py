"""T-107 parte B: QA transversal de la fase 2 (editar texto, formas, OCR).

Comprueba fidelidad fuera de lo editado, persistencia tras guardar, cifrado,
firmas y deshacer/rehacer mezclando operaciones. Solo PDFs sintéticos.
"""
from __future__ import annotations

import hashlib
import random

import pymupdf
import pytest

from conftest import PDF_PASSWORD, SCAN_TEXT
from pdfeditor.core.annotations import AnnotationService
from pdfeditor.core.document import DocumentService
from pdfeditor.core.ocr import ocr_pages, ocr_words, replace_ocr_word
from pdfeditor.core.text import delete_span, edit_span, extract_spans


@pytest.fixture
def svc():
    s = DocumentService()
    yield s
    s.close()


def _render(svc, i, zoom=1.0):
    return svc.render_page(i, zoom)


def _diff_outside(a, b, rect, zoom=1.0, pad=3):
    """Píxeles distintos fuera de rect (coordenadas de vista en puntos)."""
    assert (a.width, a.height) == (b.width, b.height)
    x0, y0 = int(rect[0] * zoom) - pad, int(rect[1] * zoom) - pad
    x1, y1 = int(rect[2] * zoom) + pad, int(rect[3] * zoom) + pad
    n = 0
    for y in range(a.height):
        ra = a.samples[y * a.stride:y * a.stride + 3 * a.width]
        rb = b.samples[y * b.stride:y * b.stride + 3 * b.width]
        if ra == rb:
            continue
        for x in range(a.width):
            if y0 <= y <= y1 and x0 <= x <= x1:
                continue
            if ra[3 * x:3 * x + 3] != rb[3 * x:3 * x + 3]:
                n += 1
    return n


def _sig(svc):
    return [hashlib.sha256(bytes(_render(svc, i).samples)).hexdigest() for i in range(svc.page_count)]


def _images(path):
    with pymupdf.open(path) as d:
        if d.needs_pass:
            d.authenticate(PDF_PASSWORD)
        return sorted(hashlib.sha256(d.xref_stream_raw(x[0])).hexdigest()
                      for p in d for x in p.get_images())


# ---------- editar texto: fidelidad fuera del span y persistencia ----------
@pytest.mark.parametrize("fx", ["pdf_text_fullfont", "pdf_text_subset", "pdf_normal"])
def test_edit_fidelity_and_persistence(svc, fx, request, tmp_path):
    src = request.getfixturevalue(fx)
    svc.open(str(src))
    spans = extract_spans(svc, 0)
    target = spans[0]
    others = [s.text for s in spans if s.id != target.id]
    before = _render(svc, 0, 2.0)
    edit_span(svc, target, "QA editado 99")
    after = _render(svc, 0, 2.0)
    assert _diff_outside(before, after, target.view_bbox, 2.0) == 0
    out = tmp_path / "editado.pdf"
    svc.save_as(str(out))
    with pymupdf.open(out) as d:
        text = d[0].get_text()
    assert "QA editado 99" in text
    for t in others:
        assert t in text
    assert _images(src) == _images(out)


@pytest.mark.parametrize("page", [0, 1, 2, 3])  # rotaciones 0, 90, 180, 270
def test_edit_on_rotated_pages(svc, pdf_rotated, page):
    svc.open(str(pdf_rotated))
    target = extract_spans(svc, page)[0]
    before = _render(svc, page)
    delete_span(svc, target)
    after = _render(svc, page)
    assert _diff_outside(before, after, target.view_bbox) == 0
    assert before.samples != after.samples  # algo cambió dentro
    svc.undo()
    assert _render(svc, page).samples == before.samples


# ---------- cifrado y firma se conservan ----------
def test_protected_edit_keeps_encryption(svc, pdf_protected, tmp_path):
    svc.open(str(pdf_protected), password=PDF_PASSWORD)
    edit_span(svc, extract_spans(svc, 0)[0], "Cifrado editado")
    AnnotationService(svc).add_shape(0, "rect", (50, 50, 150, 120))
    out = tmp_path / "prot.pdf"
    svc.save_as(str(out))
    with pymupdf.open(out) as d:
        assert d.needs_pass, "la copia editada perdió el cifrado"
        assert d.authenticate(PDF_PASSWORD)
        assert "Cifrado editado" in d[0].get_text()
        assert len(list(d[0].annots())) == 1


def test_signed_edit_keeps_signature_field(svc, pdf_signed, tmp_path):
    svc.open(str(pdf_signed))
    edit_span(svc, extract_spans(svc, 0)[0], "Firmado editado")
    out = tmp_path / "firm.pdf"
    svc.save_as(str(out))
    with pymupdf.open(out) as d:
        assert d.is_pdf and d.get_sigflags() >= 1, "se perdió el campo de firma"


# ---------- formas: aplanar no toca el original ----------
def test_flatten_leaves_original_and_rest_intact(svc, pdf_normal, tmp_path):
    original = pdf_normal.read_bytes()
    svc.open(str(pdf_normal))
    ann = AnnotationService(svc)
    rect = (100, 100, 220, 180)
    base = _render(svc, 0)
    ann.add_shape(0, "ellipse", rect)
    ann.add_text(0, (300, 300, 500, 340), "Nota QA")
    flat = tmp_path / "plano.pdf"
    ann.export_flattened(str(flat))
    assert pdf_normal.read_bytes() == original
    with pymupdf.open(flat) as d:
        assert not list(d[0].annots())
        assert "Nota QA" in d[0].get_text()
        pix = d[0].get_pixmap()
    assert d is not None
    flat_svc = DocumentService()
    flat_svc.open(str(flat))
    try:
        r = _render(flat_svc, 0)
        assert _diff_outside(base, r, (min(rect[0], 300), min(rect[1], 300), 500, 340)) == 0
    finally:
        flat_svc.close()
    assert pix.width == base.width


# ---------- OCR: buscable tras guardar, imagen intacta, edición acotada ----------
def _ocr_replace_150(svc, pdf):
    svc.open(str(pdf))
    before = _render(svc, 0)
    assert ocr_pages(svc) > 5
    w150 = next(w for w in ocr_words(svc, 0) if w.text == "150")
    replace_ocr_word(svc, w150, "200")
    return before, _render(svc, 0), w150


@pytest.mark.xfail(strict=True, reason="QA-006 (MEDIO): el texto nuevo sobresale ~4 px a la derecha del bbox OCR")
def test_ocr_replace_stays_inside_word_bbox(svc, pdf_scanned_text):
    before, after, w = _ocr_replace_150(svc, pdf_scanned_text)
    assert _diff_outside(before, after, w.bbox) == 0


def test_ocr_save_reopen_searchable(svc, pdf_scanned_text, tmp_path):
    before, after, w150 = _ocr_replace_150(svc, pdf_scanned_text)
    # tolerancia temporal por QA-006: el cambio no pasa de 8 px fuera del bbox
    assert _diff_outside(before, after, w150.bbox, pad=8) == 0
    out = tmp_path / "ocr.pdf"
    svc.save_as(str(out))
    with pymupdf.open(out) as d:
        words = {w[4] for w in d[0].get_text("words")}
    assert "200" in words and "Factura" in words and "OCR" in words
    assert _images(pdf_scanned_text)[0] in _images(out)  # la imagen original sigue


# ---------- deshacer/rehacer mezclando todo ----------
@pytest.mark.parametrize("seed", range(5))
def test_mixed_undo_redo_fuzz(svc, pdf_normal, seed):
    rnd = random.Random(seed)
    svc.open(str(pdf_normal))
    ann = AnnotationService(svc)
    s0 = _sig(svc)
    n = 0
    for _ in range(8):
        op = rnd.choice(["edit", "delete", "shape", "rotate"])
        p = rnd.randrange(svc.page_count)
        spans = extract_spans(svc, p)
        if op in ("edit", "delete") and spans:
            sp = rnd.choice(spans)
            (edit_span(svc, sp, f"fz{n}") if op == "edit" else delete_span(svc, sp))
        elif op == "shape":
            ann.add_shape(p, rnd.choice(["rect", "line", "arrow", "highlight"]), (40, 40, 140, 90))
        else:
            svc.rotate_page(p, 90)
        n += 1
    s_end = _sig(svc)
    while svc.undo():
        pass
    assert _sig(svc) == s0
    while svc.redo():
        pass
    assert _sig(svc) == s_end
