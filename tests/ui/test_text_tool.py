"""T-105: edición de texto desde la UI (visor real + core.text) y barra de herramientas."""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QInputDialog, QMainWindow

from pdfeditor.core import text as core_text
from pdfeditor.core.document import DocumentService
from pdfeditor.ui.main_window import MainWindow
from pdfeditor.ui.text_tool import TextTool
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
    tool = TextTool(v, doc)
    tool.changed.connect(v.refresh_pages)
    tool.set_active(True)
    return v, doc, tool


def _center(v, span):
    x0, y0, x1, y1 = span.view_bbox
    return v.to_viewport(span.page, (x0 + x1) / 2, (y0 + y1) / 2).toPoint()


def _first_span(doc):
    return core_text.extract_spans(doc, 0)[0]


@pytest.mark.parametrize("zoom", [0.5, 1.0, 2.0])
def test_click_selects_span_at_any_zoom(env, qtbot, zoom):
    v, doc, tool = env
    v.set_zoom(zoom)
    v.go_to_page(0)
    span = _first_span(doc)
    qtbot.mouseClick(v.viewport(), Qt.MouseButton.LeftButton, pos=_center(v, span))
    assert tool.selected == span


def test_click_empty_area_clears(env, qtbot):
    v, doc, tool = env
    qtbot.mouseClick(v.viewport(), Qt.MouseButton.LeftButton, pos=_center(v, _first_span(doc)))
    qtbot.mouseClick(v.viewport(), Qt.MouseButton.LeftButton,
                     pos=v.to_viewport(0, 300, 700).toPoint())
    assert tool.selected is None


def test_inline_edit_commits_and_undo(env, qtbot):
    v, doc, tool = env
    span = _first_span(doc)
    qtbot.mouseDClick(v.viewport(), Qt.MouseButton.LeftButton, pos=_center(v, span))
    assert tool.editor.isVisible() and tool.editor.text() == span.text
    tool.editor.selectAll()
    qtbot.keyClicks(tool.editor, "Hola mundo")
    qtbot.keyClick(tool.editor, Qt.Key.Key_Return)
    assert not tool.editor.isVisible()
    assert "Hola mundo" in core_text.page_text(doc, 0)
    assert doc.undo()
    assert span.text in core_text.page_text(doc, 0)


def test_escape_cancels_without_change(env, qtbot):
    v, doc, tool = env
    span = _first_span(doc)
    assert tool.open_editor(span)
    qtbot.keyClicks(tool.editor, "XYZ")
    qtbot.keyClick(tool.editor, Qt.Key.Key_Escape)
    assert not doc.can_undo and not tool.editor.isVisible()


def test_delete_key_removes_span(env, qtbot):
    v, doc, tool = env
    span = _first_span(doc)
    qtbot.mouseClick(v.viewport(), Qt.MouseButton.LeftButton, pos=_center(v, span))
    qtbot.keyClick(v, Qt.Key.Key_Delete)
    assert span.text not in core_text.page_text(doc, 0)
    assert tool.selected is None


def test_editor_positioned_over_span(env):
    v, doc, tool = env
    v.set_zoom(2.0)
    v.go_to_page(0)
    span = _first_span(doc)
    tool.open_editor(span)
    assert tool.editor.geometry().contains(_center(v, span))


# ---- integración en MainWindow ---------------------------------------
class _Win(MainWindow):
    """Sin el diálogo modal de cambios sin guardar al cerrar en el teardown."""
    closeEvent = QMainWindow.closeEvent


@pytest.fixture
def win(qtbot, pdf_normal):
    w = _Win(DocumentService)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    assert w.open_file(str(pdf_normal))
    return w


def test_toolbar_modes_are_exclusive(win):
    win.tool_actions["edit_text"].trigger()
    assert win.text_tool.active and win.shape_tool.mode is None
    win.tool_actions["rect"].trigger()
    assert not win.text_tool.active and win.shape_tool.mode == "rect"
    win.tool_actions["rect"].trigger()
    assert win.shape_tool.mode is None and win._tool_mode is None


def test_delete_key_goes_to_tool_not_page_delete(win, qtbot):
    pages = win.doc.page_count
    win.tool_actions["edit_text"].trigger()
    span = _first_span(win.doc)
    qtbot.mouseClick(win.viewer.viewport(), Qt.MouseButton.LeftButton, pos=_center(win.viewer, span))
    win.viewer.setFocus()
    qtbot.keyClick(win.viewer, Qt.Key.Key_Delete)
    assert win.doc.page_count == pages
    assert span.text not in core_text.page_text(win.doc, 0)


def test_properties_panel_follows_selection(win, qtbot):
    win.tool_actions["edit_text"].trigger()
    span = _first_span(win.doc)
    qtbot.mouseClick(win.viewer.viewport(), Qt.MouseButton.LeftButton, pos=_center(win.viewer, span))
    p = win.properties
    assert p.stack.currentWidget() is p.text_page and p.t_text.text() == span.text


def test_add_text_and_change_size_from_panel(win, qtbot, monkeypatch):
    monkeypatch.setattr(QInputDialog, "getMultiLineText", lambda *a, **k: ("Nuevo", True))
    win.tool_actions["text"].trigger()
    vp = win.viewer.viewport()
    a = win.viewer.to_viewport(0, 100, 400).toPoint()
    b = win.viewer.to_viewport(0, 260, 430).toPoint()
    qtbot.mousePress(vp, Qt.MouseButton.LeftButton, pos=a)
    qtbot.mouseMove(vp, b)
    qtbot.mouseRelease(vp, Qt.MouseButton.LeftButton, pos=b)
    (spec,) = win.annotations.list(0)
    assert spec.text == "Nuevo" and win.windowTitle().find("*") > 0
    win._update_annotation(spec.id, {"fontsize": 20.0})
    assert win.annotations.get(spec.id).fontsize == 20.0
    assert win.undo() and win.annotations.get(spec.id).fontsize == spec.fontsize


def test_signed_pdf_asks_before_text_edit(qtbot, pdf_signed, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    w = _Win(DocumentService)
    qtbot.addWidget(w)
    assert w.open_file(str(pdf_signed))
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: asked.append(1) or QMessageBox.StandardButton.No)
    spans = core_text.extract_spans(w.doc, 0)
    w.text_tool._select(spans[0])
    assert w.text_tool.delete_selected() is False
    assert asked and not w.doc.can_undo


# ---- T-109: PDF reabierto con OCR guardado y OCR multipágina en un paso ---
def _ocr_and_save(qtbot, path, out, extra_pages=0):
    w = _Win(DocumentService)
    qtbot.addWidget(w)
    assert w.open_file(str(path))
    for _ in range(extra_pages):
        w.doc.insert_pages_from(str(path), w.doc.page_count)
    w._refresh(0)
    assert w.run_ocr()
    qtbot.waitUntil(lambda: not w.ocr_busy(), timeout=60000)
    if out is not None:
        assert w.save_to(str(out))
    return w


def test_reopened_ocr_pdf_word_edit(qtbot, pdf_scanned_text, tmp_path):
    out = tmp_path / "ocr.pdf"
    _ocr_and_save(qtbot, pdf_scanned_text, out)
    w = _Win(DocumentService)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    assert w.open_file(str(out))
    w.tool_actions["edit_text"].trigger()
    span = next(s for s in core_text.extract_spans(w.doc, 0) if s.text.strip() == "150")
    assert span.ocr
    qtbot.mouseDClick(w.viewer.viewport(), Qt.MouseButton.LeftButton, pos=_center(w.viewer, span))
    w.text_tool.editor.setText("200")
    qtbot.keyClick(w.text_tool.editor, Qt.Key.Key_Return)
    txt = w.doc._require()[0].get_text()
    assert "200" in txt and "150" not in txt
    assert w.undo() and "150" in w.doc._require()[0].get_text()


def test_multipage_ocr_is_one_undo_step(qtbot, pdf_scanned_text):
    from pdfeditor.core import ocr as core_ocr
    w = _ocr_and_save(qtbot, pdf_scanned_text, None, extra_pages=2)
    assert not any(core_ocr.page_needs_ocr(w.doc, i) for i in range(3))
    assert w.undo()
    assert all(core_ocr.page_needs_ocr(w.doc, i) for i in range(3))
