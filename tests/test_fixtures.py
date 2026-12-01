"""Valida que cada fixture tiene la característica que promete."""
from pypdf import PdfReader
from pypdf.errors import PdfReadError
import pytest

from conftest import PDF_PASSWORD


def test_normal(pdf_normal):
    r = PdfReader(pdf_normal)
    assert len(r.pages) == 3
    assert "página 1" in r.pages[0].extract_text()
    assert len(r.pages[0].images) == 1


def test_large(pdf_large):
    assert len(PdfReader(pdf_large).pages) == 500


def test_rotated(pdf_rotated):
    assert [p.rotation for p in PdfReader(pdf_rotated).pages] == [0, 90, 180, 270]


def test_protected(pdf_protected):
    r = PdfReader(pdf_protected)
    assert r.is_encrypted
    assert r.decrypt(PDF_PASSWORD) != 0
    assert len(r.pages) == 2


def test_damaged_xref_recoverable(pdf_damaged_xref):
    assert len(PdfReader(pdf_damaged_xref, strict=False).pages) == 3


def test_damaged_truncated_fails(pdf_damaged_truncated):
    with pytest.raises(Exception):
        r = PdfReader(pdf_damaged_truncated, strict=True)
        _ = [p.extract_text() for p in r.pages]


def test_scanned_has_no_text(pdf_scanned):
    r = PdfReader(pdf_scanned)
    assert all(not p.extract_text().strip() for p in r.pages)
    assert all(len(p.images) == 1 for p in r.pages)


def test_signed_has_sig_field(pdf_signed):
    fields = PdfReader(pdf_signed).get_fields()
    assert fields["Firma1"]["/FT"] == "/Sig"


def test_qtbot_available(qtbot):
    from PySide6.QtWidgets import QWidget
    w = QWidget()
    qtbot.addWidget(w)
    assert not w.isVisible()
