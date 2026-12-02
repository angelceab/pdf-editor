"""T-205: impresión a PDF virtual (páginas, orientación, ajuste, rango, cancelación)."""
from __future__ import annotations

import pymupdf
import pytest
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import QMainWindow

from pdfeditor.core.document import DocumentService
from pdfeditor.ui.main_window import MainWindow
from pdfeditor.ui.print_dialog import (PREVIEW_LIMIT, PrintCancelled, pages_from_dialog,
                                       render_to_printer)


class _Win(MainWindow):
    closeEvent = QMainWindow.closeEvent


@pytest.fixture
def mixed_pdf(tmp_path):
    """4 páginas: vertical, horizontal, vertical, horizontal; con texto para verificar render."""
    p = tmp_path / "mixed.pdf"
    d = pymupdf.open()
    for i, (w, h) in enumerate([(595, 842), (842, 595), (595, 842), (842, 595)]):
        pg = d.new_page(width=w, height=h)
        pg.draw_rect(pymupdf.Rect(20, 20, w - 20, h - 20), color=(0, 0, 0), width=4)
        pg.insert_text((60, 120), f"Pagina {i + 1}", fontsize=40)
    d.save(p)
    return p


def _pdf_printer(path) -> QPrinter:
    pr = QPrinter(QPrinter.PrinterMode.HighResolution)
    pr.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    pr.setOutputFileName(str(path))
    pr.setResolution(150)
    return pr


@pytest.fixture
def svc(qapp, mixed_pdf):
    s = DocumentService()
    s.open(str(mixed_pdf))
    return s


def test_print_to_pdf_pages_and_orientation(svc, tmp_path):
    out = tmp_path / "out.pdf"
    assert render_to_printer(svc, _pdf_printer(out), range(4)) == 4
    d = pymupdf.open(out)
    assert d.page_count == 4
    for i, pg in enumerate(d):
        assert (pg.rect.width > pg.rect.height) == (i % 2 == 1), i


def test_fit_fills_page_and_keeps_aspect(svc, tmp_path):
    out = tmp_path / "fit.pdf"
    render_to_printer(svc, _pdf_printer(out), [1])
    pg = pymupdf.open(out)[0]
    (img,) = pg.get_image_info()
    x0, y0, x1, y1 = img["bbox"]
    assert abs((x1 - x0) / (y1 - y0) - 842 / 595) < 0.01
    area = pg.rect
    assert (x1 - x0) > 0.85 * area.width or (y1 - y0) > 0.85 * area.height


def test_range_and_current_page_from_dialog_settings(qapp):
    pr = QPrinter()
    pr.setPrintRange(QPrinter.PrintRange.PageRange)
    pr.setFromTo(2, 3)
    assert pages_from_dialog(pr, 4, 0, []) == [1, 2]
    pr.setPrintRange(QPrinter.PrintRange.CurrentPage)
    assert pages_from_dialog(pr, 4, 3, []) == [3]
    pr.setPrintRange(QPrinter.PrintRange.Selection)
    assert pages_from_dialog(pr, 4, 0, [3, 0]) == [0, 3]
    pr.setPrintRange(QPrinter.PrintRange.AllPages)
    assert pages_from_dialog(pr, 4, 0, []) == [0, 1, 2, 3]


def test_cancel_raises_and_stops(svc, tmp_path):
    calls = []
    with pytest.raises(PrintCancelled):
        render_to_printer(svc, _pdf_printer(tmp_path / "c.pdf"), range(4),
                          progress=lambda d, t: calls.append(d), cancel=lambda: len(calls) >= 1)
    assert calls == [1]


# ---- integración en la ventana (segundo plano) -------------------------
@pytest.fixture
def win(qtbot, mixed_pdf):
    w = _Win(DocumentService)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    assert w.open_file(str(mixed_pdf))
    return w


def test_window_prints_in_background(win, qtbot, tmp_path):
    out = tmp_path / "bg.pdf"
    assert win.act_print.isEnabled()
    assert win.print_dialog(_pdf_printer(out), pages=[0, 1, 3])
    assert win.ocr_busy() and win.ocr_bar.isVisible() and not win.act_delete.isEnabled()
    win.viewer.zoom_in()  # la UI responde mientras imprime
    qtbot.waitUntil(lambda: not win.ocr_busy(), timeout=60000)
    assert "Enviadas 3" in win.statusBar().currentMessage()
    assert pymupdf.open(out).page_count == 3 and win.act_delete.isEnabled()
    assert not win.doc.can_undo  # imprimir no modifica el documento


def test_window_cancel_print(win, qtbot, tmp_path):
    win.print_dialog(_pdf_printer(tmp_path / "x.pdf"), pages=list(range(4)) * 10)
    win.cancel_ocr()
    qtbot.waitUntil(lambda: not win.ocr_busy(), timeout=60000)
    assert "cancelada" in win.statusBar().currentMessage()


def test_preview_dialog_pages_and_fit_toggle(win, qtbot):
    dlg = win.print_preview(exec_dialog=False)
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.waitUntil(lambda: dlg.preview.pageCount() == 4, timeout=10000)
    dlg.fit_box.setChecked(False)
    assert not win.act_fit.isChecked()
    qtbot.waitUntil(lambda: dlg.preview.pageCount() == 4, timeout=10000)
    big = win.print_preview(pages=list(range(4)) * 20, exec_dialog=False)
    qtbot.addWidget(big)
    assert len(big.shown_pages) == PREVIEW_LIMIT
