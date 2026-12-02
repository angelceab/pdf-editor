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


# ---- diálogos Comprimir / Exportar a imágenes (usan core/export.py, T-202) ----------
def _run_job(win, qtbot, dlg):
    dlg.accept()
    assert dlg.result() == dlg.DialogCode.Accepted, dlg.error.text()
    assert win.run_assemble(*dlg.job())
    qtbot.waitUntil(lambda: not win.ocr_busy(), timeout=60000)
    return win.statusBar().currentMessage()


@pytest.fixture
def win_scan(qtbot, pdf_scanned):
    w = _Win(DocumentService)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    assert w.open_file(str(pdf_scanned))
    return w


def test_compress_dialog_levels_and_report(win_scan, qtbot, pdf_scanned, tmp_path):
    before = pdf_scanned.read_bytes()
    dlg = win_scan.compress_dialog(exec_dialog=False)
    assert dlg.level() == "media"
    dlg.level_buttons["fuerte"].setChecked(True)
    dlg.dest.setText(str(tmp_path / "c.pdf"))
    msg = _run_job(win_scan, qtbot, dlg)
    assert "% menos" in msg and (tmp_path / "c.pdf").stat().st_size < len(before)
    assert pdf_scanned.read_bytes() == before and not win_scan.doc.is_modified
    dlg = win_scan.compress_dialog(exec_dialog=False)
    dlg.dest.setText(str(tmp_path / "c.pdf"))  # ya existe: no se sobrescribe sin confirmar
    dlg.accept()
    assert dlg.result() != dlg.DialogCode.Accepted and "ya existe" in dlg.error.text()


def test_export_images_selection_progress(win, qtbot, tmp_path):
    win.thumbs.clearSelection()
    for r in (1, 3):
        win.thumbs.item(r).setSelected(True)
    dlg = win.export_images_dialog(exec_dialog=False)
    assert dlg.ranges.text() == "2,4" and "2 imagen" in dlg.info.text()
    dlg.fmt.setCurrentIndex(1)
    dlg.dpi.setValue(72)
    dlg.folder.setText(str(tmp_path / "img"))
    seen = []
    orig = win.run_assemble

    def spy(fn, msg, prog=False):
        ok = orig(fn, msg, prog)
        win._assemble_worker.progress.connect(lambda d, t: seen.append((d, t)))
        return ok
    win.run_assemble = spy
    assert "2 imagen" in _run_job(win, qtbot, dlg)
    files = sorted(p.name for p in (tmp_path / "img").iterdir())
    assert files == ["pagina_2.jpg", "pagina_4.jpg"]
    pix = pymupdf.Pixmap(str(tmp_path / "img" / "pagina_2.jpg"))
    assert (pix.width, pix.height) == (842, 595)  # página horizontal a 72 ppp
    qtbot.waitUntil(lambda: seen[-1:] == [(2, 2)], timeout=2000)


def test_export_images_cancel_cleans_up(win, qtbot, tmp_path):
    dlg = win.export_images_dialog(pages=[], exec_dialog=False)
    dlg.dpi.setValue(600)
    dlg.folder.setText(str(tmp_path / "x"))
    dlg.accept()
    fn, msg, prog = dlg.job()
    assert win.run_assemble(fn, msg, prog)
    assert win.ocr_cancel.isVisible()
    win.cancel_ocr()
    qtbot.waitUntil(lambda: not win.ocr_busy(), timeout=60000)
    assert "cancelada" in win.statusBar().currentMessage()
    assert not any((tmp_path / "x").glob("*.png"))
    assert win.ocr_cancel.text() == "Cancelar OCR"


# ---- Exportar a Word (core/export_docx.py, T-203) ------------------------------------
def test_export_word_dialog(win, qtbot, tmp_path):
    import zipfile
    dlg = win.export_word_dialog(pages=[], exec_dialog=False)
    assert "puede variar" in dlg.findChild(type(dlg.info), "word_notice").text()
    assert "4 página" in dlg.info.text()
    dlg.ranges.setText("1-2")
    dlg.dest.setText(str(tmp_path / "doc"))  # se completa la extensión
    assert "Word" in _run_job(win, qtbot, dlg)
    out = tmp_path / "doc.docx"
    xml = zipfile.ZipFile(out).read("word/document.xml").decode()
    assert "Pagina 1" in xml and "Pagina 2" in xml and "Pagina 3" not in xml
    dlg = win.export_word_dialog(pages=[], exec_dialog=False)
    dlg.dest.setText(str(out))
    dlg.accept()
    assert dlg.result() != dlg.DialogCode.Accepted and "ya existe" in dlg.error.text()


def test_export_word_unavailable_shows_error(win, qtbot, tmp_path, monkeypatch):
    from pdfeditor.core import export_docx

    def boom():
        raise export_docx.DocxUnavailable("El conversor a Word no está disponible: prueba")
    monkeypatch.setattr(export_docx, "_converter", boom)
    warned = []
    monkeypatch.setattr("pdfeditor.ui.main_window.QMessageBox.warning", lambda *a: warned.append(a[2]))
    dlg = win.export_word_dialog(pages=[], exec_dialog=False)
    dlg.dest.setText(str(tmp_path / "x.docx"))
    _run_job(win, qtbot, dlg)
    assert warned and "no está disponible" in warned[0]
    assert not (tmp_path / "x.docx").exists() and win.act_export_word.isEnabled()
