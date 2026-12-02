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
