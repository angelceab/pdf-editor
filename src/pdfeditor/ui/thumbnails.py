"""Panel de miniaturas: render perezoso de las visibles, caché LRU acotada,
arrastrar para reordenar y menú contextual. No modifica el documento: emite
señales que la ventana principal traduce a llamadas de DocumentService."""
from __future__ import annotations

from collections import OrderedDict

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QImage, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QListView, QListWidget, QListWidgetItem, QMenu

THUMB_W = 120          # px de ancho de la miniatura
THUMB_CACHE_LIMIT = 80  # miniaturas en memoria


class _Signals(QObject):
    done = Signal(int, int, QImage)  # index, generation, image


class _ThumbJob(QRunnable):
    def __init__(self, doc, index, zoom, gen, signals):
        super().__init__()
        self.doc, self.index, self.zoom, self.gen, self.signals = doc, index, zoom, gen, signals

    def run(self):
        try:
            rp = self.doc.render_page(self.index, self.zoom)
            img = QImage(rp.samples, rp.width, rp.height, rp.stride,
                         QImage.Format.Format_RGB888).copy()
        except Exception:
            img = QImage()
        self.signals.done.emit(self.index, self.gen, img)


class ThumbnailPanel(QListWidget):
    pageMoveRequested = Signal(int, int)        # src, dst
    pageActionRequested = Signal(str, list)     # acción, filas seleccionadas

    ACTIONS = (("rotate_left", "Rotar a la izquierda"), ("rotate_right", "Rotar a la derecha"),
               (None, None), ("insert_blank_before", "Insertar página en blanco antes"),
               ("insert_blank_after", "Insertar página en blanco después"),
               ("insert_from", "Insertar páginas desde PDF…"), (None, None),
               ("extract", "Extraer a PDF nuevo…"),
               ("delete", "Eliminar"))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("thumbnails")
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.TopToBottom)
        self.setWrapping(False)
        self.setMovement(QListView.Movement.Snap)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setIconSize(QSize(THUMB_W, int(THUMB_W * 1.42)))
        self.setSpacing(6)
        self.setUniformItemSizes(False)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_menu)
        self.setMinimumWidth(THUMB_W + 40)
        self._doc = None
        self._gen = 0
        self._cache: OrderedDict[int, QImage] = OrderedDict()
        self._pending: set[int] = set()
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._signals = _Signals()
        self._signals.done.connect(self._on_rendered)
        self._timer = QTimer(self, singleShot=True, interval=30, timeout=self._request_visible)
        self.verticalScrollBar().valueChanged.connect(lambda _: self._timer.start())
        self.render_requests = 0

    # ---- API ---------------------------------------------------------
    def set_document(self, doc) -> None:
        """Carga o recarga tras un cambio; invalida la caché (los índices cambian)."""
        self._gen += 1
        self._doc = doc
        self._cache.clear()
        self._pending.clear()
        self.blockSignals(True)
        self.clear()
        if doc is not None:
            ph = QPixmap(self.iconSize())
            ph.fill(QColor("white"))
            icon = QIcon(ph)
            for i in range(doc.page_count):
                it = QListWidgetItem(icon, str(i + 1))
                it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
                self.addItem(it)
        self.blockSignals(False)
        self._timer.start()

    def selected_rows(self) -> list[int]:
        return sorted(self.row(it) for it in self.selectedItems())

    def visible_rows(self) -> list[int]:
        vp = self.viewport().rect()
        return [i for i in range(self.count())
                if self.visualItemRect(self.item(i)).intersects(vp)]

    def cache_size(self) -> int:
        return len(self._cache)

    # ---- render ------------------------------------------------------
    def _request_visible(self) -> None:
        if self._doc is None:
            return
        for i in self.visible_rows():
            if i in self._cache:
                self._cache.move_to_end(i)
                continue
            if i in self._pending:
                continue
            w, _ = self._doc.page_size(i)
            self._pending.add(i)
            self.render_requests += 1
            self._pool.start(_ThumbJob(self._doc, i, THUMB_W / max(w, 1.0), self._gen, self._signals))

    def _on_rendered(self, index: int, gen: int, img: QImage) -> None:
        if gen != self._gen:
            return
        self._pending.discard(index)
        if img.isNull() or index >= self.count():
            return
        self._cache[index] = img
        while len(self._cache) > THUMB_CACHE_LIMIT:
            old, _ = self._cache.popitem(last=False)
            if old < self.count():  # liberar el pixmap del item expulsado
                ph = QPixmap(self.iconSize())
                ph.fill(QColor("white"))
                self.item(old).setIcon(QIcon(ph))
        self.item(index).setIcon(QIcon(QPixmap.fromImage(img)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._timer.start()

    def showEvent(self, e):
        super().showEvent(e)
        self._timer.start()

    # ---- arrastrar y menú --------------------------------------------
    def dropEvent(self, e):
        src = self.currentRow()
        target = self.indexAt(e.position().toPoint()).row()
        dst = self.count() - 1 if target < 0 else target
        # No dejamos que Qt mueva el item: la vista se reconstruye desde el documento.
        e.setDropAction(Qt.DropAction.IgnoreAction)
        e.accept()
        if src >= 0 and dst != src:
            self.pageMoveRequested.emit(src, dst)

    def build_menu(self) -> QMenu:
        menu = QMenu(self)
        rows = self.selected_rows()
        for key, label in self.ACTIONS:
            if key is None:
                menu.addSeparator()
                continue
            act = QAction(label, menu)
            act.setData(key)
            act.setEnabled(bool(rows) or key == "insert_from")
            act.triggered.connect(lambda _=False, k=key: self.pageActionRequested.emit(
                k, self.selected_rows()))
            menu.addAction(act)
        return menu

    def _show_menu(self, pos):
        it = self.itemAt(pos)
        if it is not None and not it.isSelected():
            self.setCurrentItem(it)
        self.build_menu().exec(self.viewport().mapToGlobal(pos))
