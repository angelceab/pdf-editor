import socket

import pytest

pytest.importorskip("pdf2docx")
docx = pytest.importorskip("docx")

from conftest import PDF_PASSWORD, WORD_PARAS, WORD_TABLE, WORD_TITLE  # noqa: E402
from pdfeditor.core.document import DocumentService  # noqa: E402
from pdfeditor.core.errors import PdfSaveError  # noqa: E402
from pdfeditor.core.export import ExportCancelled  # noqa: E402
from pdfeditor.core.export_docx import export_docx  # noqa: E402


@pytest.fixture
def no_net(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("acceso a red durante la exportación")
    monkeypatch.setattr(socket, "socket", boom)
    monkeypatch.setattr(socket, "create_connection", boom)


def _text(path):
    d = docx.Document(str(path))
    return "\n".join(p.text for p in d.paragraphs), d


def test_word_layout_text_and_table(pdf_word_layout, tmp_path, no_net):
    calls = []
    out = export_docx(str(pdf_word_layout), tmp_path / "w.docx",
                      progress=lambda a, b: calls.append((a, b)))
    text, d = _text(out)
    assert WORD_TITLE in text and all(p in text for p in WORD_PARAS)
    cells = [[c.text.strip() for c in r.cells] for t in d.tables for r in t.rows]
    for row in WORD_TABLE:
        assert row in cells
    assert calls and calls[-1][0] == calls[-1][1]


def test_normal_pdf_text_from_open_service(pdf_normal, tmp_path, no_net):
    import pymupdf
    svc = DocumentService()
    svc.open(str(pdf_normal))
    words = pymupdf.open(pdf_normal)[0].get_text().split()[:3]
    out = export_docx(svc, tmp_path / "n.docx", spec="1")
    text, _ = _text(out)
    assert words and all(w in text for w in words)


def test_protected_cancel_and_no_overwrite(pdf_protected, pdf_normal, tmp_path):
    out = export_docx((str(pdf_protected), PDF_PASSWORD), tmp_path / "p.docx", spec="1")
    assert out.stat().st_size > 0
    with pytest.raises(PdfSaveError):
        export_docx(str(pdf_normal), out)
    with pytest.raises(ExportCancelled):
        export_docx(str(pdf_normal), tmp_path / "c.docx", cancel=lambda: True)
    assert not list(tmp_path.glob("c.docx*"))
    with pytest.raises(ValueError):
        export_docx(str(pdf_normal), tmp_path / "x.doc")
