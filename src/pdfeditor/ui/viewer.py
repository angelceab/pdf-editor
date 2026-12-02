"""Visor central: scroll vertical continuo, zoom 25-400 %, render asíncrono
solo de las páginas visibles y caché LRU acotada.

Coordenadas: la UI trabaja en puntos PDF; px = pt * zoom * SCREEN_DPI / 72.
"""
from __future__ import annotations

from collections import OrderedDict

from PySide6.QtCore import QObject, QRect, QRunnable, QThreadPool, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QAbstractScrollArea

ZOOM_MIN, ZOOM_MAX = 0.25, 4.0
SCREEN_DPI = 96.0
PAGE_GAP = 12
CACHE_LIMIT = 24  # imágenes en memoria


class _Signals(QObject):
    done = Signal(int, float, int, QImage)  # index, zoom, generation, image


class _RenderJob(QRunnable):
    def __init__(self, doc, index: int, zoom: float, gen: int, signals: _Signals):
        super().__init__()
        self.doc, self.index, self.zoom, self.gen, self.signals = doc, index, zoom, gen, signals

    def run(self) -> None:
        try:
            scale = self.zoom * SCREEN_DPI / 72.0
            rp = self.doc.render_page(self.index, scale)
            img = QImage(rp.samples, rp.width, rp.height, rp.stride,
                         QImage.Format.Format_RGB888).copy()
        except Exception:  # error de render: se pinta el marcador
            img = QImage()
        self.signals.done.emit(self.index, self.zoom, self.gen, img)


class PageViewer(QAbstractScrollArea):
    currentPageChanged = Signal(int)   # índice 0-based
    zoomChanged = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._doc = None
        self._zoom = 1.0
        self._gen = 0
        self._tops: list[int] = []
        self._sizes: list[tuple[int, int]] = []
        self._cache: OrderedDict[tuple[int, float], QImage] = OrderedDict()
        self._pending: set[tuple[int, float]] = set()
        self._current = -1
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)
        self._signals = _Signals()
        self._signals.done.connect(self._on_rendered)
        self.verticalScrollBar().valueChanged.connect(self._on_scroll)
        self.horizontalScrollBar().valueChanged.connect(lambda _: self.viewport().update())
        self.render_requests = 0  # métrica para pruebas

    # ---- API pública -------------------------------------------------
    def set_document(self, doc) -> None:
        self._gen += 1
        self._doc = doc
        self._cache.clear()
        self._pending.clear()
        self._current = -1
        self._relayout()
        self.verticalScrollBar().setValue(0)
        self._on_scroll()

    def reload(self) -> None:
        """Volver a leer tamaños tras cambios en el documento."""
        self.set_document(self._doc)

    def refresh_pages(self) -> None:
        """Re-renderizar tras editar contenido sin perder la posición de scroll."""
        h, vv = self.horizontalScrollBar().value(), self.verticalScrollBar().value()
        self._gen += 1
        self._cache.clear()
        self._pending.clear()
        self._relayout()
        self.horizontalScrollBar().setValue(h)
        self.verticalScrollBar().setValue(vv)
        self._on_scroll()
        self.viewport().update()

    def zoom(self) -> float:
        return self._zoom

    def set_zoom(self, zoom: float) -> None:
        zoom = max(ZOOM_MIN, min(ZOOM_MAX, round(zoom, 4)))
        if zoom == self._zoom:
            return
        page = max(self._current, 0)
        self._zoom = zoom
        self._gen += 1
        self._pending.clear()
        self._relayout()
        self.go_to_page(page)
        self.zoomChanged.emit(zoom)
        self.viewport().update()

    def zoom_in(self) -> None:
        self.set_zoom(self._zoom * 1.25)

    def zoom_out(self) -> None:
        self.set_zoom(self._zoom / 1.25)

    def current_page(self) -> int:
        return self._current

    def go_to_page(self, index: int) -> None:
        if 0 <= index < len(self._tops):
            self.verticalScrollBar().setValue(self._tops[index] - PAGE_GAP)
            self._on_scroll()

    def visible_pages(self) -> list[int]:
        if not self._tops:
            return []
        y0 = self.verticalScrollBar().value()
        y1 = y0 + self.viewport().height()
        return [i for i, (t, (_, h)) in enumerate(zip(self._tops, self._sizes))
                if t + h >= y0 and t <= y1]

    def cache_size(self) -> int:
        return len(self._cache)

    def page_rect(self, index: int) -> QRect:
        """Rectángulo de la página en coordenadas del viewport (px)."""
        w, h = self._sizes[index]
        vw = self.viewport().width()
        x_off = -self.horizontalScrollBar().value() if self._content_w > vw else 0
        x = x_off + max(PAGE_GAP, (max(vw, self._content_w) - w) // 2)
        return QRect(x, self._tops[index] - self.verticalScrollBar().value(), w, h)

    def scale(self) -> float:
        """px de pantalla por punto PDF."""
        return self._zoom * SCREEN_DPI / 72.0

    def page_at(self, pos) -> tuple[int, float, float] | None:
        """(página, x_pt, y_pt) bajo un punto del viewport, o None."""
        for i in self.visible_pages():
            r = self.page_rect(i)
            if r.contains(pos):
                s = self.scale()
                return i, (pos.x() - r.x()) / s, (pos.y() - r.y()) / s
        return None

    def to_viewport(self, index: int, x_pt: float, y_pt: float):
        from PySide6.QtCore import QPointF
        r, s = self.page_rect(index), self.scale()
        return QPointF(r.x() + x_pt * s, r.y() + y_pt * s)

    # ---- interno -----------------------------------------------------
    def _px(self, pt: float) -> int:
        return max(1, round(pt * self._zoom * SCREEN_DPI / 72.0))

    def _relayout(self) -> None:
        self._tops, self._sizes = [], []
        y, maxw = PAGE_GAP, 0
        if self._doc is not None:
            for i in range(self._doc.page_count):
                w, h = self._doc.page_size(i)
                pw, ph = self._px(w), self._px(h)
                self._tops.append(y)
                self._sizes.append((pw, ph))
                y += ph + PAGE_GAP
                maxw = max(maxw, pw)
        vp = self.viewport().size()
        vs, hs = self.verticalScrollBar(), self.horizontalScrollBar()
        vs.setRange(0, max(0, y - vp.height()))
        vs.setPageStep(vp.height())
        vs.setSingleStep(40)
        hs.setRange(0, max(0, maxw + 2 * PAGE_GAP - vp.width()))
        hs.setPageStep(vp.width())
        self._content_w = maxw + 2 * PAGE_GAP

    def _on_scroll(self, *_):
        vis = self.visible_pages()
        if vis:
            mid = self.verticalScrollBar().value() + self.viewport().height() // 2
            cur = next((i for i in vis if self._tops[i] + self._sizes[i][1] >= mid), vis[-1])
            if self.verticalScrollBar().value() == 0:
                cur = vis[0]
            if cur != self._current:
                self._current = cur
                self.currentPageChanged.emit(cur)
        self._request(vis)
        self.viewport().update()

    def _request(self, pages) -> None:
        if self._doc is None:
            return
        for i in pages:
            key = (i, self._zoom)
            if key in self._cache or key in self._pending:
                continue
            self._pending.add(key)
            self.render_requests += 1
            self._pool.start(_RenderJob(self._doc, i, self._zoom, self._gen, self._signals))

    def _on_rendered(self, index: int, zoom: float, gen: int, img: QImage) -> None:
        self._pending.discard((index, zoom))
        if gen != self._gen or img.isNull():
            return
        self._cache[(index, zoom)] = img
        self._cache.move_to_end((index, zoom))
        while len(self._cache) > CACHE_LIMIT:
            self._cache.popitem(last=False)
        self.viewport().update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._relayout()
        self._on_scroll()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            (self.zoom_in if e.angleDelta().y() > 0 else self.zoom_out)()
            e.accept()
        else:
            super().wheelEvent(e)

    def scrollContentsBy(self, dx, dy):
        self.viewport().update()

    def paintEvent(self, _e):
        p = QPainter(self.viewport())
        p.fillRect(self.viewport().rect(), self.palette().dark())
        if not self._tops:
            return
        for i in self.visible_pages():
            r = self.page_rect(i)
            img = self._cache.get((i, self._zoom))
            if img is None:  # imagen de otro zoom como vista previa escalada
                img = next((v for (k, z), v in self._cache.items() if k == i), None)
            if img is not None:
                p.drawImage(r, img)
            else:
                p.fillRect(r, QColor("white"))
            p.setPen(QColor("#9aa0a6"))
            p.drawRect(r.adjusted(0, 0, -1, -1))
