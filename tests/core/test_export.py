import pymupdf
import pytest

from pdfeditor.core.document import DocumentService
from pdfeditor.core.errors import PdfSaveError
from pdfeditor.core.export import ExportCancelled, compress, export_images


def _render(path):
    with pymupdf.open(path) as d:
        return [p.get_pixmap(dpi=72).samples for p in d]


def test_lossless_keeps_render(pdf_normal, tmp_path):
    r = compress(str(pdf_normal), tmp_path / "c.pdf")
    assert r.before == pdf_normal.stat().st_size and r.after == r.path.stat().st_size
    assert _render(r.path) == _render(pdf_normal)


@pytest.mark.parametrize("fx", ["pdf_scanned", "pdf_large"])
def test_medium_reduces_size(fx, request, tmp_path):
    src = request.getfixturevalue(fx)
    med = compress(str(src), tmp_path / "m.pdf", "media")
    strong = compress(str(src), tmp_path / "s.pdf", "fuerte")
    assert med.after < med.before and med.saved_pct > 0
    assert strong.after <= med.after
    assert pymupdf.open(med.path).page_count == pymupdf.open(src).page_count


def test_compress_never_overwrites_and_keeps_open_doc(pdf_scanned, tmp_path):
    svc = DocumentService()
    svc.open(str(pdf_scanned))
    before = pdf_scanned.read_bytes()
    with pytest.raises(PdfSaveError):
        compress(svc, pdf_scanned, "media", overwrite=True)
    r = compress(svc, tmp_path / "x.pdf", "media")
    assert r.after < r.before and pdf_scanned.read_bytes() == before and not svc.is_modified
    with pytest.raises(PdfSaveError):
        compress(svc, r.path)
    with pytest.raises(ValueError):
        compress(svc, tmp_path / "y.pdf", "ultra")


@pytest.mark.parametrize("fmt,dpi", [("png", 72), ("jpg", 150), ("jpeg", 200)])
def test_export_images_dimensions(pdf_rotated, tmp_path, fmt, dpi):
    files = export_images(str(pdf_rotated), tmp_path / fmt, fmt=fmt, dpi=dpi)
    d = pymupdf.open(pdf_rotated)
    assert len(files) == d.page_count
    for f, page in zip(files, d):
        pix = pymupdf.Pixmap(str(f))
        assert abs(pix.width - page.rect.width * dpi / 72) <= 1
        assert abs(pix.height - page.rect.height * dpi / 72) <= 1


def test_export_range_progress_cancel(pdf_large, tmp_path):
    calls = []
    files = export_images(str(pdf_large), tmp_path / "a", dpi=36, spec="2,5-6",
                          progress=lambda a, b: calls.append((a, b)))
    assert [f.name for f in files] == ["pagina_002.png", "pagina_005.png", "pagina_006.png"]
    assert calls == [(1, 3), (2, 3), (3, 3)]
    with pytest.raises(PdfSaveError):
        export_images(str(pdf_large), tmp_path / "a", dpi=36, spec="2")
    with pytest.raises(ExportCancelled):
        export_images(str(pdf_large), tmp_path / "b", dpi=36, spec="1-10",
                      cancel=lambda: len(list((tmp_path / "b").glob("*"))) >= 2)
    assert not list((tmp_path / "b").glob("*"))
