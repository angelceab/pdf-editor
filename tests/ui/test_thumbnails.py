"""T-004: miniaturas, reordenar, menú contextual y atajos con el DocumentService real."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pymupdf
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QFileDialog, QMessageBox

from pdfeditor.core.document import DocumentService
from pdfeditor.ui.main_window import MainWindow
from pdfeditor.ui.thumbnails import THUMB_CACHE_LIMIT


@pytest.fixture
def win(qtbot, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Yes)
    w = MainWindow(DocumentService)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    return w


def _labels(doc):
    return [doc._doc[i].get_text().strip().splitlines()[0] if doc._doc[i].get_text().strip()
            else "" for i in range(doc.page_count)]


def test_thumbnails_lazy_and_bounded(win, pdf_large, qtbot):
    win.open_file(str(pdf_large))
    t = win.thumbs
    assert t.count() == 500
    qtbot.waitUntil(lambda: t.cache_size() >= len(t.visible_rows()) > 0, timeout=5000)
    assert t.render_requests < 40
    for row in range(0, 500, 25):
        t.scrollToItem(t.item(row))
        qtbot.wait(40)
    qtbot.waitUntil(lambda: not t._pending, timeout=10000)
    assert t.cache_size() <= THUMB_CACHE_LIMIT


def test_drag_reorder_calls_service_and_undo(win, pdf_normal, qtbot):
    win.open_file(str(pdf_normal))
    before = _labels(win.doc)
    win.thumbs.pageMoveRequested.emit(0, 2)
    after = _labels(win.doc)
    assert after != before and sorted(after) == sorted(before)
    assert win.windowTitle().startswith("normal.pdf*")
    assert win.act_undo.isEnabled()
    QTestKey(win, QKeySequence.StandardKey.Undo)
    assert _labels(win.doc) == before
    QTestKey(win, "Ctrl+Y")
    assert _labels(win.doc) == after


def QTestKey(win, seq):
    """Dispara la acción asociada al atajo (equivale a pulsarlo)."""
    ks = QKeySequence(seq)
    acts = [a for a in win.findChildren(type(win.act_undo)) if ks in a.shortcuts()]
    assert acts, f"Sin atajo {ks.toString()}"
    acts[0].trigger()


def test_context_menu_actions(win, pdf_normal, monkeypatch):
    win.open_file(str(pdf_normal))
    n = win.doc.page_count
    win.thumbs.setCurrentRow(1)
    menu = win.thumbs.build_menu()
    acts = {a.data(): a for a in menu.actions() if a.data()}
    assert set(acts) == {"rotate_left", "rotate_right", "insert_blank_before",
                         "insert_blank_after", "insert_from", "extract", "delete"}
    w0 = win.doc.page_size(1)
    acts["rotate_right"].trigger()
    assert win.doc.page_size(1) == (w0[1], w0[0])
    acts["insert_blank_after"].trigger()
    assert win.doc.page_count == n + 1 and win.thumbs.count() == n + 1
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(pdf_normal), ""))
    acts["insert_from"].trigger()
    assert win.doc.page_count == 2 * n + 1
    win.thumbs.setCurrentRow(0)
    QTestKey(win, QKeySequence.StandardKey.Delete)
    assert win.doc.page_count == 2 * n and win.thumbs.count() == 2 * n


def test_delete_all_pages_shows_error(win, pdf_normal, monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[1]))
    win.open_file(str(pdf_normal))
    win.thumbs.selectAll()
    assert not win.page_action("delete", win.thumbs.selected_rows())
    assert shown == ["Operación no realizada"] and win.doc.page_count == 3


def test_save_as_keeps_original_and_shortcuts_exist(win, pdf_normal, tmp_path, monkeypatch):
    src = tmp_path / "in.pdf"
    src.write_bytes(Path(pdf_normal).read_bytes())
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    win.open_file(str(src))
    win.page_action("rotate_right", [0])
    out = tmp_path / "out.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(out), ""))
    QTestKey(win, QKeySequence.StandardKey.Save)
    assert out.exists() and hashlib.sha256(src.read_bytes()).hexdigest() == digest
    assert pymupdf.open(out)[0].rotation == 90
    assert "*" not in win.windowTitle()
    for seq in (QKeySequence.StandardKey.Open, QKeySequence.StandardKey.Undo, "Ctrl+Y"):
        QKeySequence(seq)  # todos registrados
        assert [a for a in win.findChildren(type(win.act_undo)) if QKeySequence(seq) in a.shortcuts()]


def test_ctrl_wheel_zooms(win, pdf_normal, qtbot):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication
    win.open_file(str(pdf_normal))
    z = win.viewer.zoom()
    ev = QWheelEvent(QPointF(50, 50), QPointF(50, 50), QPoint(0, 0), QPoint(0, 120),
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.ControlModifier,
                     Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(win.viewer.viewport(), ev)
    assert win.viewer.zoom() > z


def test_signed_document_warns_before_edit(qtbot, pdf_signed, monkeypatch):
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: asked.append(a[1]) or QMessageBox.StandardButton.No)
    w = MainWindow(DocumentService)
    qtbot.addWidget(w)
    w.open_file(str(pdf_signed))
    n = w.doc.page_count
    assert not w.page_action("rotate_right", [0])
    assert asked == ["Documento firmado"] and w.doc.page_count == n and not w.doc.is_modified


def test_rotate_several_pages_is_one_undo_step(win, pdf_normal):
    win.open_file(str(pdf_normal))
    sizes = [win.doc.page_size(i) for i in range(3)]
    win.page_action("rotate_right", [0, 1, 2])
    assert [win.doc.page_size(i) for i in range(3)] == [(h, w) for w, h in sizes]
    assert win.undo()
    assert [win.doc.page_size(i) for i in range(3)] == sizes and not win.doc.can_undo
