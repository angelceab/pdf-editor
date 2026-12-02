"""T-106 (formas): dibujar, seleccionar, mover y borrar con el ratón sobre el visor real."""
from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QInputDialog

from pdfeditor.core.annotations import AnnotationService
from pdfeditor.core.document import DocumentService
from pdfeditor.ui.shapes_tool import ShapeTool
from pdfeditor.ui.viewer import PageViewer


@pytest.fixture
def env(qtbot, pdf_normal):
    doc = DocumentService()
    doc.open(str(pdf_normal))
    v = PageViewer()
    v.resize(900, 900)
    qtbot.addWidget(v)
    v.show()
    qtbot.waitExposed(v)
    v.set_document(doc)
    ann = AnnotationService(doc)
    tool = ShapeTool(v, ann)
    tool.changed.connect(v.reload)
    return v, doc, ann, tool


def _px(v, x, y, page=0):
    return v.to_viewport(page, x, y).toPoint()


def _drag(qtbot, v, a: QPoint, b: QPoint):
    vp = v.viewport()
    qtbot.mousePress(vp, Qt.MouseButton.LeftButton, pos=a)
    qtbot.mouseMove(vp, b)
    qtbot.mouseRelease(vp, Qt.MouseButton.LeftButton, pos=b)


def test_page_coordinates_roundtrip_any_zoom(env):
    v, *_ = env
    for z in (0.5, 1.0, 2.0):
        v.set_zoom(z)
        v.go_to_page(0)
        page, x, y = v.page_at(_px(v, 100, 150))
        assert page == 0 and abs(x - 100) < 1.5 and abs(y - 150) < 1.5


@pytest.mark.parametrize("kind", ["rect", "ellipse", "highlight", "line", "arrow"])
def test_draw_each_shape(env, qtbot, kind):
    v, doc, ann, tool = env
    tool.set_mode(kind)
    _drag(qtbot, v, _px(v, 100, 100), _px(v, 200, 160))
    specs = ann.list(0)
    assert len(specs) == 1 and specs[0].kind == kind
    x0, y0, x1, y1 = specs[0].rect
    assert abs(min(x0, x1) - 100) < 3 and abs(max(y0, y1) - 160) < 3
    assert doc.can_undo


def test_click_without_drag_creates_nothing(env, qtbot):
    v, _, ann, tool = env
    tool.set_mode("rect")
    qtbot.mouseClick(v.viewport(), Qt.MouseButton.LeftButton, pos=_px(v, 100, 100))
    assert ann.list(0) == []


def test_add_text(env, qtbot, monkeypatch):
    v, _, ann, tool = env
    monkeypatch.setattr(QInputDialog, "getMultiLineText", lambda *a, **k: ("Hola", True))
    tool.set_mode("text")
    _drag(qtbot, v, _px(v, 100, 300), _px(v, 250, 330))
    (spec,) = ann.list(0)
    assert spec.kind == "text" and spec.text == "Hola"


def test_select_move_delete_and_undo(env, qtbot):
    v, doc, ann, tool = env
    ann.add_shape(0, "rect", (100, 100, 200, 160))
    v.reload()
    tool.set_mode("select")
    _drag(qtbot, v, _px(v, 150, 130), _px(v, 180, 150))
    (spec,) = ann.list(0)
    assert abs(spec.rect[0] - 130) < 2 and abs(spec.rect[1] - 120) < 2
    assert tool.selected == spec.id
    qtbot.keyClick(v, Qt.Key.Key_Delete)
    assert ann.list(0) == [] and tool.selected is None
    assert doc.undo() and len(ann.list(0)) == 1


def test_select_empty_area_clears_selection(env, qtbot):
    v, _, ann, tool = env
    ann.add_shape(0, "rect", (100, 100, 200, 160))
    tool.set_mode("select")
    qtbot.mouseClick(v.viewport(), Qt.MouseButton.LeftButton, pos=_px(v, 150, 130))
    assert tool.selected
    qtbot.mouseClick(v.viewport(), Qt.MouseButton.LeftButton, pos=_px(v, 400, 600))
    assert tool.selected is None


# ---- botón de OCR (T-106) ---------------------------------------------
from PySide6.QtWidgets import QMainWindow  # noqa: E402

from pdfeditor.core import ocr as core_ocr  # noqa: E402
from pdfeditor.core import text as core_text  # noqa: E402
from pdfeditor.ui.main_window import MainWindow  # noqa: E402


class _Win(MainWindow):
    closeEvent = QMainWindow.closeEvent  # sin diálogo modal en el teardown


@pytest.fixture
def scan_win(qtbot, pdf_scanned_text):
    w = _Win(DocumentService)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    assert w.open_file(str(pdf_scanned_text))
    return w


def _words(doc, page=0):
    return " ".join(x.text for x in core_ocr.ocr_words(doc, page))


def test_ocr_button_runs_in_background_with_progress(scan_win, qtbot):
    from conftest import SCAN_TEXT
    w = scan_win
    assert w.act_ocr.isEnabled() and core_ocr.page_needs_ocr(w.doc, 0)
    with qtbot.waitSignal(w.ocr_bar.valueChanged, timeout=60000):
        assert w.run_ocr()
        assert w.ocr_busy() and w.ocr_bar.isVisible() and w.ocr_cancel.isVisible()
        assert not w.act_save.isEnabled() and not w.tool_actions["rect"].isEnabled()
        w.viewer.zoom_in()  # la UI sigue respondiendo durante el OCR
    qtbot.waitUntil(lambda: not w.ocr_busy(), timeout=60000)
    assert not w.ocr_bar.isVisible() and w.act_save.isEnabled()
    for word in " ".join(SCAN_TEXT).split():
        assert word in _words(w.doc)
    assert "OCR terminado" in w.statusBar().currentMessage()
    assert w.undo() and _words(w.doc) == ""


def test_ocr_cancel_leaves_document_untouched(scan_win, qtbot):
    w = scan_win
    path = w._path
    for _ in range(3):  # 4 páginas escaneadas
        w.doc.insert_pages_from(path, w.doc.page_count)
    w._refresh(0)
    assert w.doc.page_count == 4
    with qtbot.waitSignal(w.ocr_bar.valueChanged, timeout=60000):
        w.run_ocr()
    w.cancel_ocr()  # tras al menos una página procesada
    assert w.ocr_bar.value() < 4
    qtbot.waitUntil(lambda: not w.ocr_busy(), timeout=60000)
    assert all(core_ocr.page_needs_ocr(w.doc, i) for i in range(w.doc.page_count))
    assert "cancelado" in w.statusBar().currentMessage()


def test_ocr_missing_models_shows_warning(scan_win, qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[1]))
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    monkeypatch.setattr(core_ocr, "_REPO_TESSDATA", tmp_path / "nada")
    assert scan_win.run_ocr(tessdata=str(tmp_path / "nada"))
    qtbot.waitUntil(lambda: not scan_win.ocr_busy(), timeout=30000)
    assert shown == ["OCR no realizado"] and not scan_win.doc.can_undo


def test_no_scanned_pages_message(qtbot, pdf_normal):
    w = _Win(DocumentService)
    qtbot.addWidget(w)
    w.open_file(str(pdf_normal))
    assert w.run_ocr() is False and "No hay páginas" in w.statusBar().currentMessage()


def test_edit_ocr_word_uses_ocr_replace(scan_win, qtbot):
    w = scan_win
    w.run_ocr()
    qtbot.waitUntil(lambda: not w.ocr_busy(), timeout=60000)
    w.tool_actions["edit_text"].trigger()
    span = next(s for s in core_text.extract_spans(w.doc, 0) if s.text.strip() == "150")
    x0, y0, x1, y1 = span.view_bbox
    pos = w.viewer.to_viewport(0, (x0 + x1) / 2, (y0 + y1) / 2).toPoint()
    qtbot.mouseDClick(w.viewer.viewport(), Qt.MouseButton.LeftButton, pos=pos)
    assert w.text_tool.editor.isVisible()
    w.text_tool.editor.setText("200")
    qtbot.keyClick(w.text_tool.editor, Qt.Key.Key_Return)
    txt = w.doc._require()[0].get_text()
    assert "200" in txt and "150" not in txt
