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
from .thumbnails import ThumbnailPanel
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

        self._path: str | None = None
        self.thumbs = ThumbnailPanel()
        self.thumbs.currentRowChanged.connect(self._on_thumb_selected)
        self.thumbs.pageMoveRequested.connect(self.move_page)
        self.thumbs.pageActionRequested.connect(self.page_action)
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
        self.act_save = QAction("Guardar como", self, shortcut=QKeySequence.StandardKey.Save,
                                triggered=self.save_dialog)
        self.act_undo = QAction("Deshacer", self, shortcut=QKeySequence.StandardKey.Undo,
                                triggered=self.undo)
        self.act_redo = QAction("Rehacer", self, shortcut=QKeySequence("Ctrl+Y"),
                                triggered=self.redo)
        self.act_delete = QAction("Eliminar página", self, shortcut=QKeySequence.StandardKey.Delete,
                                  triggered=lambda: self.page_action("delete", self.thumbs.selected_rows()))
        self.act_rotate = QAction("Rotar", self, shortcut=QKeySequence("Ctrl+R"),
                                  triggered=lambda: self.page_action("rotate_right", self.thumbs.selected_rows()))
        self.act_theme = QAction("Tema oscuro", self, checkable=True, toggled=self._toggle_theme)
        tb.addAction(self.act_open)
        tb.addAction(self.act_save)
        tb.addSeparator()
        tb.addAction(self.act_undo)
        tb.addAction(self.act_redo)
        tb.addAction(self.act_rotate)
        tb.addAction(self.act_delete)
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
        for w in (self.act_zoom_in, self.act_zoom_out, self.zoom_box, self.page_spin,
                  self.act_save, self.act_delete, self.act_rotate):
            w.setEnabled(has)
        self.act_undo.setEnabled(has and bool(getattr(self.doc, "can_undo", False)))
        self.act_redo.setEnabled(has and bool(getattr(self.doc, "can_redo", False)))
        if has and self._path:
            mod = "*" if getattr(self.doc, "is_modified", False) else ""
            self.setWindowTitle(f"{Path(self._path).name}{mod} — PDF Editor")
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
        self._path = path
        self.thumbs.set_document(doc)
        self.viewer.set_document(doc)
        self._update_state()
        self.statusBar().showMessage(f"{doc.page_count} páginas", 4000)
        return True

    def save_dialog(self) -> bool:
        if self.doc is None:
            return False
        base = str(Path(self._path).with_name(Path(self._path).stem + "_editado.pdf"))
        path, _ = QFileDialog.getSaveFileName(self, "Guardar como", base, "Documentos PDF (*.pdf)")
        return self.save_to(path) if path else False

    def save_to(self, path: str) -> bool:
        overwrite = False
        if self._path and Path(path).resolve() == Path(self._path).resolve():
            ans = QMessageBox.question(self, "Sobrescribir original",
                                       "Vas a reemplazar el archivo original. ¿Continuar?")
            if ans != QMessageBox.StandardButton.Yes:
                return False
            overwrite = True
        try:
            self.doc.save_as(path, overwrite=overwrite) if overwrite else self.doc.save_as(path)
        except Exception as exc:
            QMessageBox.warning(self, "No se pudo guardar", str(exc))
            return False
        self.statusBar().showMessage(f"Guardado en {path}", 4000)
        self._update_state()
        return True

    # ---- operaciones de página --------------------------------------
    def _mutate(self, fn, keep_page: int | None = None) -> bool:
        if self.doc is None:
            return False
        if getattr(self.doc, "has_signatures", False) and not getattr(self, "_sig_ack", False):
            ans = QMessageBox.question(
                self, "Documento firmado",
                "Este documento tiene firmas digitales. Modificarlo las invalidará. ¿Continuar?")
            if ans != QMessageBox.StandardButton.Yes:
                return False
            self._sig_ack = True
        page = self.viewer.current_page() if keep_page is None else keep_page
        try:
            result = fn()
        except Exception as exc:
            QMessageBox.warning(self, "Operación no realizada", str(exc) or type(exc).__name__)
            return False
        if result is False:
            return False
        self._refresh(page)
        return True

    def _refresh(self, page: int) -> None:
        n = self.doc.page_count
        page = max(0, min(page, n - 1))
        self.thumbs.set_document(self.doc)
        self.viewer.reload()
        self.viewer.go_to_page(page)
        self._on_page_changed(page)
        self._update_state()

    def move_page(self, src: int, dst: int) -> bool:
        return self._mutate(lambda: self.doc.move_page(src, dst), keep_page=dst)

    def undo(self) -> bool:
        return self._mutate(self.doc.undo) if self.doc is not None else False

    def redo(self) -> bool:
        return self._mutate(self.doc.redo) if self.doc is not None else False

    def page_action(self, action: str, rows: list[int]) -> bool:
        if self.doc is None:
            return False
        rows = rows or ([self.viewer.current_page()] if self.viewer.current_page() >= 0 else [])
        if action == "insert_from":
            path, _ = QFileDialog.getOpenFileName(self, "Insertar desde PDF", "",
                                                  "Documentos PDF (*.pdf)")
            at = (rows[-1] + 1) if rows else self.doc.page_count
            return bool(path) and self._mutate(lambda: self.doc.insert_pages_from(path, at), at)
        if not rows:
            return False
        if action in ("rotate_left", "rotate_right"):
            deg = -90 if action == "rotate_left" else 90
            return self._mutate(lambda: [self.doc.rotate_page(i, deg) for i in rows], rows[0])
        if action == "delete":
            return self._mutate(lambda: self.doc.delete_pages(rows), rows[0])
        if action == "insert_blank_before":
            return self._mutate(lambda: self.doc.insert_blank_page(rows[0]), rows[0])
        if action == "insert_blank_after":
            return self._mutate(lambda: self.doc.insert_blank_page(rows[-1] + 1), rows[-1] + 1)
        raise ValueError(action)

    def closeEvent(self, e):
        if self.doc is not None and getattr(self.doc, "is_modified", False):
            ans = QMessageBox.question(
                self, "Cambios sin guardar", "Hay cambios sin guardar. ¿Salir de todos modos?")
            if ans != QMessageBox.StandardButton.Yes:
                e.ignore()
                return
        super().closeEvent(e)

    # ---- señales -----------------------------------------------------
    def _on_thumb_selected(self, row: int) -> None:
        if row >= 0 and row != self.viewer.current_page() and len(self.thumbs.selectedItems()) <= 1:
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
