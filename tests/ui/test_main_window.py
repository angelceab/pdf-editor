"""T-002: ventana principal con un DocumentService simulado (mock hasta T-001)."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass

import pytest
from PySide6.QtWidgets import QApplication

from pdfeditor.ui.main_window import MainWindow
from pdfeditor.ui.themes import apply_theme
from pdfeditor.ui.viewer import CACHE_LIMIT


@dataclass
class RenderedPage:
    width: int
    height: int
    stride: int
    samples: bytes


class PdfPasswordRequired(Exception):
    pass


class MockDoc:
    """Cumple la interfaz de docs/INTERFACES.md; render lento para detectar bloqueos."""

    def __init__(self, pages=320, delay=0.02, password=None):
        self.page_count = pages
        self.delay, self.password = delay, password
        self.rendered: list[int] = []
        self.render_threads: set[str] = set()

    def open(self, path, password=None):
        if path.endswith("broken.pdf"):
            raise OSError("archivo dañado")
        if self.password and password != self.password:
            raise PdfPasswordRequired()

    def close(self):
        pass

    def page_size(self, i):
        return (612.0, 792.0)

    def render_page(self, i, zoom):
        self.render_threads.add(threading.current_thread().name)
        time.sleep(self.delay)
        self.rendered.append(i)
        w, h = max(1, int(612 * zoom)), max(1, int(792 * zoom))
        return RenderedPage(w, h, w * 3, bytes(w * h * 3))


@pytest.fixture
def win(qtbot):
    holder = {}

    def factory():
        holder["doc"] = MockDoc(**holder.get("kw", {}))
        return holder["doc"]

    w = MainWindow(factory)
    w.holder = holder
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    return w


def test_layout_has_required_parts(win):
    assert win.findChild(type(win.thumbs), "thumbnails") is win.thumbs
    assert win.findChild(object, "toolbar_main") is not None
    assert win.findChild(object, "dock_properties") is not None
    assert not win.page_spin.isEnabled()  # sin documento


def test_open_large_doc_renders_only_visible_pages(win, qtbot):
    t0 = time.perf_counter()
    assert win.open_file("big.pdf")
    assert time.perf_counter() - t0 < 0.5  # abrir no espera al render
    doc = win.holder["doc"]
    assert win.page_total.text().strip() == "/ 320"
    assert win.thumbs.count() == 320
    qtbot.waitUntil(lambda: len(doc.rendered) >= len(win.viewer.visible_pages()), timeout=3000)
    assert len(doc.rendered) <= 5
    assert "MainThread" not in doc.render_threads


def test_ui_stays_responsive_while_rendering(win, qtbot):
    win.holder["kw"] = {"delay": 0.3}
    win.open_file("big.pdf")
    t0 = time.perf_counter()
    QApplication.processEvents()
    win.viewer.go_to_page(150)
    QApplication.processEvents()
    assert time.perf_counter() - t0 < 0.2
    assert win.page_spin.value() == 151


def test_zoom_range_and_cache_bound(win, qtbot):
    win.open_file("big.pdf")
    v = win.viewer
    v.set_zoom(0.01)
    assert v.zoom() == 0.25
    v.set_zoom(99)
    assert v.zoom() == 4.0
    assert win.zoom_box.currentText() == "400%"
    win.zoom_box.setCurrentText("150")
    win._on_zoom_text()
    assert v.zoom() == 1.5
    v.set_zoom(0.25)
    for p in range(0, 320, 7):
        v.go_to_page(p)
        qtbot.wait(5)
    qtbot.waitUntil(lambda: not v._pending, timeout=5000)
    assert v.cache_size() <= CACHE_LIMIT


def test_page_navigation_syncs_indicator_and_thumbs(win, qtbot):
    win.open_file("big.pdf")
    win.page_spin.setValue(42)
    win.page_spin.editingFinished.emit()
    assert win.viewer.current_page() == 41
    assert win.thumbs.currentRow() == 41
    win.thumbs.setCurrentRow(9)
    assert win.page_spin.value() == 10


def test_open_errors_are_handled(win, monkeypatch):
    from PySide6.QtWidgets import QInputDialog, QMessageBox
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[1]))
    assert not win.open_file("broken.pdf")
    assert shown == ["No se pudo abrir el archivo"] and win.doc is None
    win.holder["kw"] = {"password": "s3cret"}
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("s3cret", True))
    assert win.open_file("locked.pdf")


def test_themes_switch(win):
    app = QApplication.instance()
    win.act_theme.setChecked(True)
    assert app.property("pdfeditor_theme") == "dark"
    win.act_theme.setChecked(False)
    assert app.property("pdfeditor_theme") == "light"
    with pytest.raises(ValueError):
        apply_theme(app, "neon")


# ---- Integración con el DocumentService real (T-001) ----------------------

@pytest.fixture
def real_win(qtbot):
    from pdfeditor.core.document import DocumentService
    w = MainWindow(DocumentService)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    return w


def test_real_large_pdf_renders_visible_pages(real_win, pdf_large, qtbot):
    t0 = time.perf_counter()
    assert real_win.open_file(str(pdf_large))
    assert time.perf_counter() - t0 < 2.0
    v = real_win.viewer
    assert real_win.doc.page_count == 500
    qtbot.waitUntil(lambda: v.cache_size() >= len(v.visible_pages()), timeout=5000)
    assert v.render_requests <= 5
    v.go_to_page(400)
    v.set_zoom(4.0)
    qtbot.waitUntil(lambda: not v._pending, timeout=10000)
    assert v.cache_size() <= CACHE_LIMIT and real_win.page_spin.value() == 401


def test_real_rotated_and_protected(real_win, pdf_rotated, pdf_protected, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    from conftest import PDF_PASSWORD
    assert real_win.open_file(str(pdf_rotated))
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: (PDF_PASSWORD, True))
    assert real_win.open_file(str(pdf_protected))


def test_real_damaged_shows_error_or_repairs(real_win, pdf_damaged_truncated, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[1]))
    ok = real_win.open_file(str(pdf_damaged_truncated))
    assert ok or shown == ["No se pudo abrir el archivo"]
