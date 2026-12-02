"""Herramienta de edición de texto existente (T-105).

Modo activo: pasar el ratón resalta el fragmento (span) bajo el cursor; clic lo
selecciona y doble clic (o Intro) abre un editor en línea sobre su posición.
Intro confirma (texto vacío = borrar), Esc cancela, Supr borra el seleccionado.
Toda edición pasa por core.text.edit_span/delete_span (T-102), en puntos PDF.
"""
from __future__ import annotations

import shiboken6

from typing import Callable

from PySide6.QtCore import QEvent, QObject, QRect, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QLineEdit

from ..core import ocr as core_ocr
from ..core import text as core_text

HIT_TOL_PT = 1.5


class _InlineEditor(QLineEdit):
    committed = Signal(str)
    cancelled = Signal()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.committed.emit(self.text())
        elif e.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
        else:
            super().keyPressEvent(e)


class TextTool(QObject):
    changed = Signal()                       # documento modificado
    selectionChanged = Signal(object)        # TextSpan | None
    fontSubstituted = Signal(str, str)       # fuente original, fuente usada

    def __init__(self, viewer, doc, confirm_edit: Callable[[], bool] | None = None, parent=None):
        super().__init__(parent or viewer)  # vive y muere con el visor
        self.viewer, self.doc = viewer, doc
        self.confirm_edit = confirm_edit or (lambda: True)
        self.active = False
        self.selected: core_text.TextSpan | None = None
        self._spans_cache: dict[int, list] = {}
        self.ocr_pages: set[int] = set()   # páginas cuyo texto viene del OCR (T-106)
        vp = viewer.viewport()
        self._hover = QFrame(vp)
        self._hover.setStyleSheet("border: 1px dashed #2f81f7; background: rgba(47,129,247,30);")
        self._hover.hide()
        self._sel = QFrame(vp)
        self._sel.setStyleSheet("border: 2px solid #2f81f7; background: transparent;")
        self._sel.hide()
        for f in (self._hover, self._sel):
            f.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.editor = _InlineEditor(vp)
        self.editor.hide()
        self.editor.committed.connect(self._commit)
        self.editor.cancelled.connect(self.close_editor)
        vp.installEventFilter(self)
        viewer.installEventFilter(self)
        viewer.verticalScrollBar().valueChanged.connect(self._reposition)
        viewer.horizontalScrollBar().valueChanged.connect(self._reposition)
        viewer.zoomChanged.connect(lambda _: self._reposition())
        vp.setMouseTracking(True)

    # ---- API ---------------------------------------------------------
    def set_active(self, on: bool) -> None:
        self.active = on
        if not on:
            self.close_editor()
            self._select(None)
            self._hover.hide()
        self.viewer.viewport().setCursor(
            Qt.CursorShape.IBeamCursor if on else Qt.CursorShape.ArrowCursor)

    def invalidate(self) -> None:
        """Llamar tras cualquier cambio del documento."""
        self._spans_cache.clear()
        self.close_editor()
        self._select(None)

    def spans(self, page: int):
        if page not in self._spans_cache:
            self._spans_cache[page] = core_text.extract_spans(self.doc, page)
        return self._spans_cache[page]

    def span_at(self, pos):
        hit = self.viewer.page_at(pos)
        if hit is None:
            return None
        page, x, y = hit
        best = None
        for s in self.spans(page):
            x0, y0, x1, y1 = s.view_bbox
            if x0 - HIT_TOL_PT <= x <= x1 + HIT_TOL_PT and y0 - HIT_TOL_PT <= y <= y1 + HIT_TOL_PT:
                area = (x1 - x0) * (y1 - y0)
                if best is None or area < best[0]:
                    best = (area, s)
        return best[1] if best else None

    def open_editor(self, span=None) -> bool:
        span = span or self.selected
        if span is None:
            return False
        self._select(span)
        r = self._px_rect(span)
        f = QFont(self.editor.font())
        f.setPixelSize(max(8, int(span.size * self.viewer.scale())))
        f.setBold(span.bold)
        f.setItalic(span.italic)
        self.editor.setFont(f)
        self.editor.setText(span.text)
        self.editor.setGeometry(r.adjusted(-2, -3, max(60, r.width() // 2), 3))
        self.editor.show()
        self.editor.setFocus()
        self.editor.selectAll()
        return True

    def close_editor(self) -> None:
        if self.editor.isVisible():
            self.editor.hide()
            self.viewer.setFocus()

    def edit_selected(self, text: str) -> bool:
        if self.selected is None or not self.confirm_edit():
            return False
        span = self.selected
        word = self._ocr_word(span) if span.page in self.ocr_pages else None
        if word is not None:  # texto OCR: tapar con el fondo y escribir con la tinta
            core_ocr.replace_ocr_word(self.doc, word, text)
            self.invalidate()
            self.changed.emit()
            return True
        res = core_text.edit_span(self.doc, span, text)
        if res.substituted and text:
            self.fontSubstituted.emit(span.font.split("+")[-1], res.font)
        self.invalidate()
        self.changed.emit()
        return True

    def delete_selected(self) -> bool:
        return self.edit_selected("")

    # ---- interno -----------------------------------------------------
    def _ocr_word(self, span):
        cx, cy = (span.bbox[0] + span.bbox[2]) / 2, (span.bbox[1] + span.bbox[3]) / 2
        for w in core_ocr.ocr_words(self.doc, span.page):
            x0, y0, x1, y1 = w.bbox
            if x0 <= cx <= x1 and y0 <= cy <= y1 and w.text.strip() == span.text.strip():
                return w
        return None

    def _commit(self, text: str) -> None:
        span = self.selected
        self.close_editor()
        if span is not None and text != span.text:
            self.edit_selected(text)

    def _px_rect(self, span) -> QRect:
        x0, y0, x1, y1 = span.view_bbox
        a = self.viewer.to_viewport(span.page, x0, y0).toPoint()
        b = self.viewer.to_viewport(span.page, x1, y1).toPoint()
        return QRect(a, b).normalized()

    def _select(self, span) -> None:
        self.selected = span
        if span is None:
            self._sel.hide()
        else:
            self._sel.setGeometry(self._px_rect(span).adjusted(-2, -2, 2, 2))
            self._sel.show()
        self.selectionChanged.emit(span)

    def _reposition(self, *_):
        self._hover.hide()
        if self.selected is not None:
            self._sel.setGeometry(self._px_rect(self.selected).adjusted(-2, -2, 2, 2))
            if self.editor.isVisible():
                self.editor.move(self._px_rect(self.selected).topLeft() + self.editor.rect().topLeft())

    def eventFilter(self, obj, ev):
        if not shiboken6.isValid(self.viewer):  # visor en destrucción
            return False
        if not self.active:
            return False
        t = ev.type()
        if (t == QEvent.Type.ShortcutOverride and self.selected
                and ev.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace)):
            ev.accept()
            return True
        if t == QEvent.Type.KeyPress and not self.editor.hasFocus():
            if ev.key() == Qt.Key.Key_Delete and self.selected is not None:
                self.delete_selected()
                return True
            if ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F2):
                return self.open_editor()
            if ev.key() == Qt.Key.Key_Escape:
                self._select(None)
                return True
            return False
        if obj is not self.viewer.viewport():
            return False
        if t == QEvent.Type.MouseMove:
            s = self.span_at(ev.position().toPoint())
            if s is None:
                self._hover.hide()
            else:
                self._hover.setGeometry(self._px_rect(s).adjusted(-1, -1, 1, 1))
                self._hover.show()
            return False
        if t == QEvent.Type.MouseButtonPress and ev.button() == Qt.MouseButton.LeftButton:
            self.close_editor()
            self._select(self.span_at(ev.position().toPoint()))
            return True
        if t == QEvent.Type.MouseButtonDblClick and ev.button() == Qt.MouseButton.LeftButton:
            s = self.span_at(ev.position().toPoint())
            return self.open_editor(s) if s else True
        return False
