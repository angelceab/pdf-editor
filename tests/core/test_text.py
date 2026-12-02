import pytest

from pdfeditor.core.document import DocumentService
from pdfeditor.core.text import extract_spans, page_text


@pytest.fixture
def svc():
    s = DocumentService()
    yield s
    s.close()


def _dark_in(svc, page, rect):
    rp = svc.render_page(page, 1.0)
    x0, y0, x1, y1 = (int(v) for v in rect)
    for y in range(max(y0, 0), min(y1, rp.height)):
        row = y * rp.stride
        for x in range(max(x0, 0), min(x1, rp.width)):
            if rp.samples[row + 3 * x] < 100:
                return True
    return False


def test_normal_spans(svc, pdf_normal):
    svc.open(str(pdf_normal))
    sp = extract_spans(svc, 0)
    assert sp[0].text.startswith("Documento normal") and sp[0].font == "Helvetica-Bold"
    assert sp[0].size == 16 and sp[0].bold and sp[0].color == (0, 0, 0)
    assert any(s.font == "Courier" and s.size == 10 for s in sp)
    assert all(s.bbox == s.view_bbox for s in sp)  # sin rotación coinciden
    assert len({s.id for s in sp}) == len(sp)
    assert "Documento normal" in page_text(svc, 0)


def test_rotated_view_bbox(svc, pdf_rotated):
    svc.open(str(pdf_rotated))
    for p in range(svc.page_count):
        w, h = svc.page_size(p)
        sp = extract_spans(svc, p)
        assert sp and "áéíóú ñ" in page_text(svc, p)
        for s in sp[:3]:
            x0, y0, x1, y1 = s.view_bbox
            assert 0 <= x0 < x1 <= w + 1 and 0 <= y0 < y1 <= h + 1
            assert _dark_in(svc, p, s.view_bbox), (p, s.text)


def test_only_requested_page_loaded(svc, pdf_large):
    svc.open(str(pdf_large))
    extract_spans(svc, 250)
    assert len(svc._doc._page_refs) <= 1


def test_errors(svc, pdf_normal):
    svc.open(str(pdf_normal))
    with pytest.raises(IndexError):
        extract_spans(svc, 999)
