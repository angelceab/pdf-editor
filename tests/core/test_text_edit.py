import hashlib
from pathlib import Path

import pymupdf
import pytest

from pdfeditor.core.document import DocumentService
from pdfeditor.core.text import delete_span, edit_span, extract_spans

DEJAVU = str(Path(__file__).resolve().parents[1] / "fixtures" / "fonts" / "DejaVuSans.ttf")  # en el repo: igual en Windows


@pytest.fixture
def svc():
    s = DocumentService()
    yield s
    s.close()


def _page_hash(svc, i):
    p = svc._doc[i]
    return hashlib.sha1(p.read_contents()).hexdigest()


def _render(svc, i):
    return svc.render_page(i, 1.0)


def _diff_outside(a, b, rect, pad=2):
    x0, y0, x1, y1 = (int(rect[0]) - pad, int(rect[1]) - pad, int(rect[2]) + pad, int(rect[3]) + pad)
    n = 0
    for y in range(a.height):
        row = y * a.stride
        inside_y = y0 <= y <= y1
        for x in range(a.width):
            if inside_y and x0 <= x <= x1:
                continue
            k = row + 3 * x
            if a.samples[k:k + 3] != b.samples[k:k + 3]:
                n += 1
    return n


def _images(svc, i):
    return sorted(hashlib.sha1(svc._doc.xref_stream_raw(x[0])).hexdigest()
                  for x in svc._doc[i].get_images())


def test_edit_keeps_rest_and_undo(svc, pdf_normal):
    svc.open(str(pdf_normal))
    spans = extract_spans(svc, 0)
    target = spans[1]
    others = [(s.text, s.font, s.size) for s in spans if s is not target]
    before, imgs, h0 = _render(svc, 0), _images(svc, 0), _page_hash(svc, 0)
    h_other = _page_hash(svc, 1)
    res = edit_span(svc, target, "Texto cambiado ñ")
    assert not res.substituted and res.font == "cour"
    after = extract_spans(svc, 0)
    assert any(s.text == "Texto cambiado ñ" and s.font == "Courier" and s.size == target.size
               for s in after)
    assert [(s.text, s.font, s.size) for s in after if s.text != "Texto cambiado ñ"] == others
    assert _images(svc, 0) == imgs
    assert _diff_outside(before, _render(svc, 0), target.bbox) == 0
    assert _page_hash(svc, 1) == h_other
    assert svc.undo()
    assert _page_hash(svc, 0) == h0 and _render(svc, 0).samples == before.samples
    assert svc.redo() and any(s.text == "Texto cambiado ñ" for s in extract_spans(svc, 0))


def test_delete_span(svc, pdf_normal, tmp_path):
    svc.open(str(pdf_normal))
    target = extract_spans(svc, 0)[0]
    delete_span(svc, target)
    assert all(s.text != target.text for s in extract_spans(svc, 0))
    out = tmp_path / "e.pdf"
    svc.save_as(str(out))
    r = DocumentService(); r.open(str(out))
    assert all(s.text != target.text for s in extract_spans(r, 0))
    r.close()


def test_rotated_page_edit(svc, pdf_rotated):
    svc.open(str(pdf_rotated))
    t = extract_spans(svc, 1)[0]
    edit_span(svc, t, "Girada")
    n = [s for s in extract_spans(svc, 1) if s.text == "Girada"]
    assert n and abs(n[0].origin[0] - t.origin[0]) < 0.5 and abs(n[0].origin[1] - t.origin[1]) < 0.5


def test_embedded_font_reused_or_substituted(svc, tmp_path):
    d = pymupdf.open()
    p = d.new_page()
    p.insert_font(fontname="dv", fontfile=DEJAVU)
    p.insert_text((72, 100), "Fuente incrustada", fontname="dv", fontsize=12)
    full = tmp_path / "full.pdf"
    d.save(full)  # fuente completa incrustada
    d.subset_fonts()
    sub = tmp_path / "sub.pdf"
    d.save(sub)
    svc.open(str(full))
    t = extract_spans(svc, 0)[0]
    res = edit_span(svc, t, "Zqxw ñ")
    assert not res.substituted and res.font.startswith("NX")
    assert any(s.text == "Zqxw ñ" and "DejaVu" in s.font for s in extract_spans(svc, 0))
    svc.open(str(sub))
    res = edit_span(svc, extract_spans(svc, 0)[0], "Zqxw")
    assert res.substituted and res.font in ("helv", "tiro", "cour")


def test_stale_span_rejected(svc, pdf_normal):
    svc.open(str(pdf_normal))
    t = extract_spans(svc, 0)[1]
    edit_span(svc, t, "uno")
    with pytest.raises(ValueError):
        edit_span(svc, t, "dos")
