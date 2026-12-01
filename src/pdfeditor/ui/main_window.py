"""Ventana principal: toolbar, miniaturas (izq.), visor (centro), propiedades (der.)."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QApplication, QComboBox, QDockWidget, QFileDialog,
                               QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QMessageBox, QSpinBox)

from .themes import apply_theme
from .viewer import ZOOM_MAX, ZOOM_MIN, PageViewer

ZOOM_PRESETS = [25, 50, 75, 100, 125, 150, 200, 300, 400]


def _is_password_error(exc: Exception) -> bool:
    return type(exc).__name__ == "PdfPasswordRequired"


class MainWindow(QMainWindow):
    def __init__(self, doc_factory: Callable[[], object]):
        super().__init__()
        self._doc_factory = doc_factory
        self.doc = None
        self.setWindowTitle("PDF Editor")
        self.resize(1280, 800)

        self.viewer = PageViewer(self)
        self.setCentralWidget(self.viewer)

        self.thumbs = QListWidget()
        self.thumbs.setObjectName("thumbnails")
        self.thumbs.currentRowChanged.connect(self._on_thumb_selected)
        d = QDockWidget("Páginas", self)
        d.setObjectName("dock_pages")
        d.setWidget(self.thumbs)
        d.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, d)

        self.properties = QLabel("Sin selección")
        self.properties.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        p = QDockWidget("Propiedades", self)
        p.setObjectName("dock_properties")
        p.setWidget(self.properties)
        p.setMinimumWidth(200)
        p.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, p)

        self._build_toolbar()
        self.viewer.currentPageChanged.connect(self._on_page_changed)
        self.viewer.zoomChanged.connect(self._on_zoom_changed)
        self._update_state()

    # ---- UI ----------------------------------------------------------
    def _build_toolbar(self) -> None:
        tb = self.addToolBar("Principal")
        tb.setObjectName("toolbar_main")
        tb.setMovable(False)
        self.act_open = QAction("Abrir", self, shortcut=QKeySequence.StandardKey.Open,
                                triggered=self.open_dialog)
        self.act_zoom_out = QAction("−", self, shortcut=QKeySequence.StandardKey.ZoomOut,
                                    triggered=self.viewer.zoom_out, toolTip="Alejar")
        self.act_zoom_in = QAction("+", self, shortcut=QKeySequence.StandardKey.ZoomIn,
                                   triggered=self.viewer.zoom_in, toolTip="Acercar")
        self.act_theme = QAction("Tema oscuro", self, checkable=True, toggled=self._toggle_theme)
        tb.addAction(self.act_open)
        tb.addSeparator()
        tb.addAction(self.act_zoom_out)
        self.zoom_box = QComboBox(editable=True)
        self.zoom_box.addItems([f"{z}%" for z in ZOOM_PRESETS])
        self.zoom_box.setCurrentText("100%")
        self.zoom_box.lineEdit().editingFinished.connect(self._on_zoom_text)
        self.zoom_box.textActivated.connect(lambda _: self._on_zoom_text())
        tb.addWidget(self.zoom_box)
        tb.addAction(self.act_zoom_in)
        tb.addSeparator()
        self.page_spin = QSpinBox(minimum=1, maximum=1)
        self.page_spin.editingFinished.connect(
            lambda: self.viewer.go_to_page(self.page_spin.value() - 1))
        self.page_total = QLabel(" / 0 ")
        tb.addWidget(QLabel(" Página "))
        tb.addWidget(self.page_spin)
        tb.addWidget(self.page_total)
        tb.addSeparator()
        tb.addAction(self.act_theme)

    def _update_state(self) -> None:
        has = self.doc is not None
        n = self.doc.page_count if has else 0
        for w in (self.act_zoom_in, self.act_zoom_out, self.zoom_box, self.page_spin):
            w.setEnabled(has)
        self.page_spin.setMaximum(max(1, n))
        self.page_total.setText(f" / {n} ")

    # ---- archivo -----------------------------------------------------
    def open_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Abrir PDF", "", "Documentos PDF (*.pdf)")
        if path:
            self.open_file(path)

    def open_file(self, path: str, password: str | None = None) -> bool:
        doc = self._doc_factory()
        try:
            doc.open(path, password)
        except Exception as exc:
            if _is_password_error(exc):
                pwd, ok = QInputDialog.getText(
                    self, "Documento protegido",
                    f"«{Path(path).name}» está protegido. Introduce la contraseña:",
                    QLineEdit.EchoMode.Password)
                return self.open_file(path, pwd) if ok else False
            QMessageBox.warning(self, "No se pudo abrir el archivo",
                                f"No se pudo abrir «{Path(path).name}».\n\n{exc}")
            return False
        if self.doc is not None:
            self.doc.close()
        self.doc = doc
        self.setWindowTitle(f"{Path(path).name} — PDF Editor")
        self._fill_thumbs()
        self.viewer.set_document(doc)
        self._update_state()
        self.statusBar().showMessage(f"{doc.page_count} páginas", 4000)
        return True

    def _fill_thumbs(self) -> None:
        # Marcadores ligeros; las imágenes llegan en T-004.
        self.thumbs.blockSignals(True)
        self.thumbs.clear()
        self.thumbs.addItems([str(i + 1) for i in range(self.doc.page_count)])
        self.thumbs.blockSignals(False)

    # ---- señales -----------------------------------------------------
    def _on_thumb_selected(self, row: int) -> None:
        if row >= 0 and row != self.viewer.current_page():
            self.viewer.go_to_page(row)

    def _on_page_changed(self, index: int) -> None:
        self.page_spin.blockSignals(True)
        self.page_spin.setValue(index + 1)
        self.page_spin.blockSignals(False)
        self.thumbs.blockSignals(True)
        self.thumbs.setCurrentRow(index)
        self.thumbs.blockSignals(False)

    def _on_zoom_changed(self, zoom: float) -> None:
        self.zoom_box.setCurrentText(f"{round(zoom * 100)}%")

    def _on_zoom_text(self) -> None:
        txt = self.zoom_box.currentText().strip().rstrip("%").replace(",", ".")
        try:
            val = float(txt) / 100
        except ValueError:
            self._on_zoom_changed(self.viewer.zoom())
            return
        self.viewer.set_zoom(min(ZOOM_MAX, max(ZOOM_MIN, val)))
        self._on_zoom_changed(self.viewer.zoom())

    def _toggle_theme(self, dark: bool) -> None:
        apply_theme(QApplication.instance(), "dark" if dark else "light")
