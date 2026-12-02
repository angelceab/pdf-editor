"""Herramienta de formas (T-106, parte formas).

Traduce el ratón sobre el visor a llamadas de AnnotationService (T-103).
Modos: None (inactivo), "select" (seleccionar/mover/borrar) o un tipo de forma
("rect", "ellipse", "line", "arrow", "highlight", "text").
Coordenadas: siempre en puntos PDF; la conversión la hace PageViewer.
"""
from __future__ import annotations

import shiboken6

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, Signal
from PySide6.QtWidgets import QInputDialog, QRubberBand

SHAPE_KINDS = ("rect", "ellipse", "line", "arrow", "highlight", "text")
MIN_SIZE_PT = 3.0
HIT_TOL_PT = 4.0


class ShapeTool(QObject):
    changed = Signal()                 # el documento cambió: refrescar vista
    selectionChanged = Signal(object)  # AnnSpec | None

    def __init__(self, viewer, annotations, confirm_edit=None, parent=None):
        super().__init__(parent or viewer)  # vive y muere con el visor
        self.viewer, self.ann = viewer, annotations
        self.confirm_edit = confirm_edit or (lambda: True)
        self.mode: str | None = None
        self.color = (1.0, 0.0, 0.0)
        self.fill = None
        self.width = 1.5
        self.selected: str | None = None
        self._start = None      # (page, x_pt, y_pt)
        self._press_px: QPoint | None = None
        self._band = QRubberBand(QRubberBand.Shape.Rectangle, viewer.viewport())
        viewer.viewport().installEventFilter(self)
        viewer.installEventFilter(self)

    # ---- API ---------------------------------------------------------
    def set_mode(self, mode: str | None) -> None:
        if mode not in (None, "select", *SHAPE_KINDS):
            raise ValueError(mode)
        self.mode = mode
        self.viewer.viewport().setCursor(
            Qt.CursorShape.ArrowCursor if mode in (None, "select") else Qt.CursorShape.CrossCursor)
        if mode != "select":
            self._select(None)

    def hit_test(self, page: int, x: float, y: float) -> str | None:
        for spec in reversed(self.ann.list(page)):
            x0, y0, x1, y1 = spec.rect
            lo_x, hi_x, lo_y, hi_y = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
            if lo_x - HIT_TOL_PT <= x <= hi_x + HIT_TOL_PT and lo_y - HIT_TOL_PT <= y <= hi_y + HIT_TOL_PT:
                return spec.id
        return None

    def delete_selected(self) -> bool:
        if not self.selected or not self.confirm_edit():
            return False
        self.ann.delete(self.selected)
        self._select(None)
        self.changed.emit()
        return True

    # ---- eventos -----------------------------------------------------
    def eventFilter(self, obj, ev):
        if not shiboken6.isValid(self.viewer):  # visor en destrucción
            return False
        if self.mode is None:
            return False
        t = ev.type()
        if (t == QEvent.Type.ShortcutOverride and self.selected
                and ev.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace)):
            ev.accept()
            return True
        if t == QEvent.Type.KeyPress and ev.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            return self.delete_selected()
        if obj is not self.viewer.viewport():
            return False
        if t == QEvent.Type.MouseButtonPress and ev.button() == Qt.MouseButton.LeftButton:
            return self._press(ev.position().toPoint())
        if t == QEvent.Type.MouseMove and self._start is not None:
            self._band.setGeometry(QRect(self._press_px, ev.position().toPoint()).normalized())
            return True
        if t == QEvent.Type.MouseButtonRelease and self._start is not None:
            return self._release(ev.position().toPoint())
        return False

    def _press(self, pos: QPoint) -> bool:
        hit = self.viewer.page_at(pos)
        if hit is None:
            self._select(None)
            return False
        self._start, self._press_px = hit, pos
        if self.mode == "select":
            self._select(self.hit_test(*hit))
            if self.selected is None:
                self._start = None
                return True
        self._band.setGeometry(QRect(pos, pos))
        self._band.setVisible(self.mode != "select")
        return True

    def _release(self, pos: QPoint) -> bool:
        page, x0, y0 = self._start
        self._start = None
        self._band.hide()
        s = self.viewer.scale()
        r = self.viewer.page_rect(page)
        x1 = (min(max(pos.x(), r.left()), r.right()) - r.x()) / s
        y1 = (min(max(pos.y(), r.top()), r.bottom()) - r.y()) / s
        if self.mode == "select":
            if self.selected and (abs(x1 - x0) > 0.5 or abs(y1 - y0) > 0.5) and self.confirm_edit():
                self.ann.move(self.selected, x1 - x0, y1 - y0)
                self._select(self.selected)
                self.changed.emit()
            return True
        if abs(x1 - x0) < MIN_SIZE_PT and abs(y1 - y0) < MIN_SIZE_PT:
            return True  # clic sin arrastre: no crea nada
        if self.mode in ("line", "arrow"):
            rect = (x0, y0, x1, y1)
        else:
            rect = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        if not self.confirm_edit():
            return True
        if self.mode == "text":
            text, ok = QInputDialog.getMultiLineText(self.viewer, "Agregar texto", "Texto:")
            if not ok or not text.strip():
                return True
            new_id = self.ann.add_text(page, rect, text, color=self.color)
        else:
            new_id = self.ann.add_shape(page, self.mode, rect, color=self.color,
                                        fill=self.fill, width=self.width)
        self.changed.emit()
        self.selected = new_id
        return True

    def _select(self, ann_id: str | None) -> None:
        self.selected = ann_id
        self.selectionChanged.emit(self.ann.get(ann_id) if ann_id else None)
