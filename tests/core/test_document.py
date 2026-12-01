import hashlib

import pytest

from pdfeditor.core.document import DocumentService
from pdfeditor.core.errors import (NoDocumentError, PdfOpenError,
                                   PdfPasswordRequired, PdfSaveError)
from conftest import PDF_PASSWORD


def _sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.fixture
def svc():
    s = DocumentService()
    yield s
    s.close()


def test_open_normal_render(svc, pdf_normal):
    svc.open(str(pdf_normal))
    assert svc.page_count >= 1 and not svc.is_modified
    w, h = svc.page_size(0)
    rp = svc.render_page(0, 1.0)
    assert abs(rp.width - w) <= 1 and abs(rp.height - h) <= 1
    assert len(rp.samples) == rp.stride * rp.height


def test_rotated_size(svc, pdf_rotated):
    svc.open(str(pdf_rotated))
    w, h = svc.page_size(0)
    rp = svc.render_page(0, 2.0)
    assert (rp.width > rp.height) == (w > h)


def test_protected(svc, pdf_protected):
    with pytest.raises(PdfPasswordRequired):
        svc.open(str(pdf_protected))
    with pytest.raises(PdfPasswordRequired):
        svc.open(str(pdf_protected), "mala")
    svc.open(str(pdf_protected), PDF_PASSWORD)
    assert svc.page_count >= 1


@pytest.mark.parametrize("name", ["damaged_xref", "damaged_truncated"])
def test_damaged_controlled(svc, pdf_dir, name):
    try:
        svc.open(str(pdf_dir / f"{name}.pdf"))
    except PdfOpenError:
        return
    svc.render_page(0, 1.0)  # reparado: debe poder renderizar


def test_missing_and_not_pdf(svc, tmp_path):
    with pytest.raises(PdfOpenError):
        svc.open(str(tmp_path / "no.pdf"))
    f = tmp_path / "x.pdf"
    f.write_bytes(b"no es pdf")
    with pytest.raises(PdfOpenError):
        svc.open(str(f))


def test_save_as_keeps_original(svc, pdf_normal, tmp_path):
    before = _sha(pdf_normal)
    svc.open(str(pdf_normal))
    out = tmp_path / "copia.pdf"
    svc.save_as(str(out))
    assert _sha(pdf_normal) == before and out.exists()
    with pytest.raises(PdfSaveError):
        svc.save_as(str(pdf_normal))
    assert _sha(pdf_normal) == before
    s2 = DocumentService()
    s2.open(str(out))
    assert s2.page_count == svc.page_count
    s2.close()


def test_signatures(svc, pdf_signed, pdf_normal):
    svc.open(str(pdf_signed))
    assert svc.has_signatures
    svc.open(str(pdf_normal))
    assert not svc.has_signatures


def test_large_lazy(svc, pdf_large):
    svc.open(str(pdf_large))
    assert svc.page_count == 500
    svc.render_page(499, 0.5)


def test_no_document(svc):
    assert svc.page_count == 0
    with pytest.raises(NoDocumentError):
        svc.render_page(0, 1.0)


def test_protected_copy_reencrypted(svc, pdf_protected, tmp_path):
    import pymupdf
    svc.open(str(pdf_protected), PDF_PASSWORD)
    out = tmp_path / "c.pdf"
    svc.save_as(str(out))
    d = pymupdf.open(str(out))
    assert d.needs_pass and d.authenticate(PDF_PASSWORD)
