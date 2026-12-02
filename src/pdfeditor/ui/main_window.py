"""Ventana principal: toolbar, miniaturas (izq.), visor (centro), propiedades (der.)."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (QApplication, QComboBox, QDockWidget, QFileDialog,
                               QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QMessageBox, QProgressBar,
                               QMenu, QPushButton, QSpinBox, QToolButton)

from .assemble_dialogs import AssembleWorker, ExtractDialog, MergeDialog, SplitDialog
from .export_dialogs import CompressDialog, ExportImagesDialog, ExportWordDialog
from .ocr_runner import OcrWorker
from .print_dialog import PrintPreviewDialog, PrintWorker, make_print_dialog, pages_from_dialog
from .properties import PropertiesPanel
from .shapes_tool import ShapeTool
from .text_tool import TextTool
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

        self.properties = PropertiesPanel()
        self.properties.annotationChangeRequested.connect(self._update_annotation)
        self.annotations = None
        self.shape_tool = None
        self.text_tool = None
        self._tool_mode: str | None = None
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
        self.act_print = QAction("Imprimir…", self, shortcut=QKeySequence.StandardKey.Print,
                                 triggered=lambda: self.print_dialog())
        self.act_preview = QAction("Vista previa…", self, triggered=lambda: self.print_preview())
        self.act_fit = QAction("Ajustar al papel", self, checkable=True, checked=True)
        menu = QMenu(self)
        menu.addActions([self.act_print, self.act_preview])
        menu.addSeparator()
        menu.addAction(self.act_fit)
        self.print_button = QToolButton(text="Imprimir", menu=menu,
                                        popupMode=QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.print_button.setDefaultAction(self.act_print)
        self.print_button.setText("Imprimir")
        tb.addWidget(self.print_button)
        self.addAction(self.act_print)
        self.act_merge = QAction("Unir PDFs…", self, triggered=lambda: self.merge_dialog())
        self.act_split = QAction("Dividir PDF…", self, triggered=lambda: self.split_dialog())
        self.act_extract = QAction("Extraer páginas…", self, shortcut=QKeySequence("Ctrl+Shift+E"),
                                   triggered=lambda: self.extract_dialog())
        pages_menu = QMenu(self)
        pages_menu.addActions([self.act_merge, self.act_split, self.act_extract])
        self.pages_button = QToolButton(text="Unir / Dividir", menu=pages_menu,
                                        popupMode=QToolButton.ToolButtonPopupMode.InstantPopup,
                                        toolTip="Unir PDFs, dividir o extraer páginas a un PDF nuevo")
        tb.addWidget(self.pages_button)
        self.addAction(self.act_extract)
        self.act_compress = QAction("Comprimir PDF…", self, triggered=lambda: self.compress_dialog())
        self.act_export_images = QAction("Exportar a imágenes…", self,
                                         triggered=lambda: self.export_images_dialog())
        export_menu = QMenu(self)
        self.act_export_word = QAction("Exportar a Word…", self,
                                       triggered=lambda: self.export_word_dialog())
        export_menu.addActions([self.act_compress, self.act_export_images, self.act_export_word])
        self.export_button = QToolButton(text="Exportar", menu=export_menu,
                                         popupMode=QToolButton.ToolButtonPopupMode.InstantPopup,
                                         toolTip="Comprimir o exportar a imágenes (crea archivos nuevos)")
        tb.addWidget(self.export_button)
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

        self.addToolBarBreak()  # segunda fila: no cabe todo en 1280 px
        tools = self.addToolBar("Herramientas")
        tools.setObjectName("toolbar_tools")
        tools.setMovable(False)
        self.tool_group = QActionGroup(self)
        self.tool_group.setExclusionPolicy(QActionGroup.ExclusionPolicy.ExclusiveOptional)
        self.tool_actions: dict[str, QAction] = {}
        for mode, label, key in (("edit_text", "Editar texto", "T"), ("text", "Agregar texto", "Shift+T"),
                                 ("select", "Seleccionar formas", "V"), ("rect", "Rectángulo", "R"),
                                 ("ellipse", "Elipse", "E"), ("line", "Línea", "L"),
                                 ("arrow", "Flecha", "A"), ("highlight", "Resaltar", "H")):
            a = QAction(label, self, checkable=True, shortcut=QKeySequence(key))
            a.toggled.connect(lambda on, m=mode: self.set_tool(m if on else None)
                              if on or self._tool_mode == m else None)
            self.tool_group.addAction(a)
            tools.addAction(a)
            self.tool_actions[mode] = a
        tools.addSeparator()
        self.act_ocr = QAction("Reconocer texto (OCR)", self, triggered=self.run_ocr,
                               toolTip="Hace buscable y editable el texto de páginas escaneadas")
        tools.addAction(self.act_ocr)

        self.ocr_bar = QProgressBar(maximumWidth=220, textVisible=True)
        self.ocr_cancel = QPushButton("Cancelar OCR", clicked=self.cancel_ocr)
        for w in (self.ocr_bar, self.ocr_cancel):
            self.statusBar().addPermanentWidget(w)
            w.hide()
        self._ocr_worker: OcrWorker | None = None
        self._print_worker: PrintWorker | None = None
        self._assemble_worker: AssembleWorker | None = None

    def _update_state(self) -> None:
        has = self.doc is not None
        n = self.doc.page_count if has else 0
        for w in (self.act_zoom_in, self.act_zoom_out, self.zoom_box, self.page_spin,
                  self.act_save, self.act_delete, self.act_rotate, *self.tool_actions.values(),
                  self.act_ocr, self.act_undo, self.act_redo, self.act_open,
                  self.act_print, self.act_preview, self.act_split, self.act_extract,
                  self.act_merge, self.act_compress, self.act_export_images,
                  self.act_export_word):
            w.setEnabled(has or w in (self.act_open, self.act_merge))
        self.act_undo.setEnabled(has and bool(getattr(self.doc, "can_undo", False)))
        self.act_redo.setEnabled(has and bool(getattr(self.doc, "can_redo", False)))
        if has and self._path:
            mod = "*" if getattr(self.doc, "is_modified", False) else ""
            self.setWindowTitle(f"{Path(self._path).name}{mod} — PDF Editor")
        self.page_spin.setMaximum(max(1, n))
        self.page_total.setText(f" / {n} ")
        if self.ocr_busy():  # durante el OCR solo se navega y se hace zoom
            for w in (self.act_save, self.act_delete, self.act_rotate, self.act_ocr, self.act_open,
                      self.act_undo, self.act_redo, self.act_print, self.act_preview,
                      self.act_merge, self.act_split, self.act_extract,
                      self.act_compress, self.act_export_images, self.act_export_word,
                      *self.tool_actions.values()):
                w.setEnabled(False)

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
        self._setup_tools(doc)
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
        if self.doc is None or self.ocr_busy():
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
        if self.text_tool is not None:
            self.text_tool.invalidate()
        if self.shape_tool is not None:
            self.shape_tool._select(None)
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
        if action == "extract":
            return self.extract_dialog(rows) is not None
        if action == "insert_from":
            path, _ = QFileDialog.getOpenFileName(self, "Insertar desde PDF", "",
                                                  "Documentos PDF (*.pdf)")
            at = (rows[-1] + 1) if rows else self.doc.page_count
            return bool(path) and self._mutate(lambda: self.doc.insert_pages_from(path, at), at)
        if not rows:
            return False
        if action in ("rotate_left", "rotate_right"):
            deg = -90 if action == "rotate_left" else 90
            return self._mutate(lambda: self.doc.rotate_pages(rows, deg), rows[0])
        if action == "delete":
            return self._mutate(lambda: self.doc.delete_pages(rows), rows[0])
        if action == "insert_blank_before":
            return self._mutate(lambda: self.doc.insert_blank_page(rows[0]), rows[0])
        if action == "insert_blank_after":
            return self._mutate(lambda: self.doc.insert_blank_page(rows[-1] + 1), rows[-1] + 1)
        raise ValueError(action)

    def closeEvent(self, e):
        for w in (self._ocr_worker, self._print_worker):
            if w is not None:
                w.cancel()
                w.wait()
        if self._assemble_worker is not None:
            self._assemble_worker.cancel()  # solo la exportación a imágenes lo atiende
            self._assemble_worker.wait()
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

    # ---- herramientas de edición (T-105 / T-106) ---------------------
    def _setup_tools(self, doc) -> None:
        from ..core.annotations import AnnotationService

        for tool in (self.shape_tool, self.text_tool):
            if tool is not None:
                tool.set_mode(None) if isinstance(tool, ShapeTool) else tool.set_active(False)
                self.viewer.viewport().removeEventFilter(tool)
                self.viewer.removeEventFilter(tool)
                tool.deleteLater()
        self.annotations = AnnotationService(doc)
        self.shape_tool = ShapeTool(self.viewer, self.annotations, self._confirm_edit, self)
        self.shape_tool.changed.connect(self._after_content_edit)
        self.shape_tool.selectionChanged.connect(self.properties.show_annotation)
        self.text_tool = TextTool(self.viewer, doc, self._confirm_edit, self)
        self.text_tool.changed.connect(self._after_content_edit)
        self.text_tool.selectionChanged.connect(self.properties.show_span)
        self.text_tool.fontSubstituted.connect(lambda orig, used: self.statusBar().showMessage(
            f"La fuente «{orig}» no admite el texto nuevo; se usó una equivalente ({used}).", 8000))
        self.properties.show_none()
        self._tool_mode = None
        for a in self.tool_actions.values():
            a.setChecked(False)

    def set_tool(self, mode: str | None) -> None:
        if self.shape_tool is None:
            return
        self._tool_mode = mode
        self.text_tool.set_active(mode == "edit_text")
        self.shape_tool.set_mode(mode if mode not in (None, "edit_text") else None)
        self.properties.show_none()
        a = self.tool_actions.get(mode)
        if a is not None and not a.isChecked():
            a.setChecked(True)
        elif mode is None:
            for a in self.tool_actions.values():
                a.setChecked(False)

    # ---- OCR (T-106) -------------------------------------------------
    def ocr_busy(self) -> bool:
        """Hay un trabajo en segundo plano (OCR o impresión): no se modifica el documento."""
        return any(getattr(self, n, None) is not None
                   for n in ("_ocr_worker", "_print_worker", "_assemble_worker"))

    def run_ocr(self, pages: list[int] | None = None, tessdata: str | None = None) -> bool:
        from ..core import ocr as core_ocr

        if self.doc is None or self.ocr_busy():
            return False
        if pages is None:
            pages = [i for i in range(self.doc.page_count) if core_ocr.page_needs_ocr(self.doc, i)]
        if not pages:
            self.statusBar().showMessage("No hay páginas escaneadas que necesiten OCR.", 5000)
            return False
        if not self._confirm_edit():
            return False
        self.set_tool(None)
        w = OcrWorker(self.doc, pages, tessdata=tessdata, parent=self)
        w.progress.connect(self._ocr_progress)
        w.succeeded.connect(self._ocr_done)
        w.cancelled.connect(lambda: self._ocr_end("OCR cancelado; no se hicieron cambios."))
        w.failed.connect(self._ocr_failed)
        self._ocr_worker = w
        self.ocr_bar.setRange(0, len(pages))
        self.ocr_bar.setValue(0)
        self.ocr_bar.setFormat("OCR %v/%m páginas")
        self.ocr_bar.show()
        self.ocr_cancel.setEnabled(True)
        self.ocr_cancel.show()
        self._update_state()
        w.start()
        return True

    def cancel_ocr(self) -> None:
        if self._assemble_worker is not None:
            self._assemble_worker.cancel()
            self.ocr_cancel.setEnabled(False)
            self.statusBar().showMessage("Cancelando exportación…")
            return
        if self._print_worker is not None:
            self._print_worker.cancel()
            self.ocr_cancel.setEnabled(False)
            self.statusBar().showMessage("Cancelando impresión…")
            return
        if self._ocr_worker is not None:
            self._ocr_worker.cancel()
            self.ocr_cancel.setEnabled(False)
            self.statusBar().showMessage("Cancelando OCR…")

    def _ocr_progress(self, done: int, total: int) -> None:
        self.ocr_bar.setValue(done)

    def _ocr_done(self, pages: list, words: int) -> None:
        self._ocr_end(f"OCR terminado: {words} palabras en {len(pages)} página(s). "
                      "Usa «Editar texto» para corregirlas.")

    def _ocr_failed(self, msg: str) -> None:
        self._ocr_end("OCR no realizado.")
        QMessageBox.warning(self, "OCR no realizado", msg)

    def _ocr_end(self, msg: str) -> None:
        w, self._ocr_worker = self._ocr_worker, None
        if w is not None:
            w.wait()
            w.deleteLater()
        self.ocr_bar.hide()
        self.ocr_cancel.hide()
        self._refresh(self.viewer.current_page())
        self.statusBar().showMessage(msg, 8000)

    # ---- impresión (T-205) -------------------------------------------
    def _print_pages_default(self) -> list[int]:
        sel = self.thumbs.selected_rows()
        return sorted(sel) if len(sel) > 1 else list(range(self.doc.page_count))

    def print_dialog(self, printer: QPrinter | None = None, pages: list[int] | None = None) -> bool:
        """Muestra el diálogo del sistema (si no se pasan páginas) e imprime en segundo plano."""
        if self.doc is None or self.ocr_busy():
            return False
        printer = printer or QPrinter(QPrinter.PrinterMode.HighResolution)
        if pages is None:
            sel = self.thumbs.selected_rows()
            dlg = make_print_dialog(printer, self.doc.page_count, len(sel) > 1, self)
            if dlg.exec() != dlg.DialogCode.Accepted:
                return False
            pages = pages_from_dialog(printer, self.doc.page_count,
                                      max(0, self.viewer.current_page()), sel)
        if not pages:
            return False
        printer.setDocName(Path(self._path).name if self._path else "PDF Editor")
        w = PrintWorker(self.doc, printer, pages, self.act_fit.isChecked(), self)
        w.progress.connect(lambda d, t: self.ocr_bar.setValue(d))
        w.succeeded.connect(lambda n: self._print_end(f"Enviadas {n} página(s) a la impresora."))
        w.cancelled.connect(lambda: self._print_end("Impresión cancelada."))
        w.failed.connect(self._print_failed)
        self._print_worker = w
        self._printer = printer  # vive hasta que termine el trabajo
        self.set_tool(None)
        self.ocr_bar.setRange(0, len(pages))
        self.ocr_bar.setValue(0)
        self.ocr_bar.setFormat("Imprimiendo %v/%m")
        self.ocr_bar.show()
        self.ocr_cancel.setText("Cancelar")
        self.ocr_cancel.setEnabled(True)
        self.ocr_cancel.show()
        self._update_state()
        w.start()
        return True

    def print_preview(self, pages: list[int] | None = None, exec_dialog: bool = True):
        if self.doc is None or self.ocr_busy():
            return None
        pages = self._print_pages_default() if pages is None else pages
        dlg = PrintPreviewDialog(self.doc, pages, self.act_fit.isChecked(), self)
        dlg.fit_box.toggled.connect(self.act_fit.setChecked)
        if exec_dialog and dlg.exec() == dlg.DialogCode.Accepted:
            self.print_dialog()
        return dlg

    def _print_failed(self, msg: str) -> None:
        self._print_end("Impresión no realizada.")
        QMessageBox.warning(self, "Impresión no realizada", msg)

    def _print_end(self, msg: str) -> None:
        w, self._print_worker = self._print_worker, None
        if w is not None:
            w.wait()
            w.deleteLater()
        self.ocr_bar.hide()
        self.ocr_cancel.hide()
        self.ocr_cancel.setText("Cancelar OCR")
        self._update_state()
        self.statusBar().showMessage(msg, 8000)

    def _confirm_edit(self) -> bool:
        if getattr(self.doc, "has_signatures", False) and not getattr(self, "_sig_ack", False):
            ans = QMessageBox.question(
                self, "Documento firmado",
                "Este documento tiene firmas digitales. Modificarlo las invalidará. ¿Continuar?")
            if ans != QMessageBox.StandardButton.Yes:
                return False
            self._sig_ack = True
        return True

    def _after_content_edit(self) -> None:
        self.viewer.refresh_pages()
        self.thumbs.set_document(self.doc)
        self._update_state()

    def _update_annotation(self, ann_id: str, changes: dict) -> None:
        if self.annotations is None or not self._confirm_edit():
            return
        try:
            self.annotations.update(ann_id, **changes)
        except Exception as exc:
            QMessageBox.warning(self, "Operación no realizada", str(exc) or type(exc).__name__)
            return
        self._after_content_edit()
        self.properties.show_annotation(self.annotations.get(ann_id))

    # ---- unir / dividir / extraer (T-204) ----------------------------
    def _run_dialog(self, dlg, exec_dialog: bool):
        if exec_dialog and dlg.exec() == dlg.DialogCode.Accepted:
            self.run_assemble(*dlg.job())
        return dlg

    def merge_dialog(self, exec_dialog: bool = True):
        if self.ocr_busy():
            return None
        return self._run_dialog(MergeDialog(self.doc, self._path if self.doc else None, self),
                                exec_dialog)

    def split_dialog(self, exec_dialog: bool = True):
        if self.doc is None or self.ocr_busy():
            return None
        return self._run_dialog(SplitDialog(self.doc, self._path, self), exec_dialog)

    def extract_dialog(self, pages: list[int] | None = None, exec_dialog: bool = True):
        if self.doc is None or self.ocr_busy():
            return None
        pages = self.thumbs.selected_rows() if pages is None else pages
        return self._run_dialog(ExtractDialog(self.doc, self._path, pages, self), exec_dialog)

    def compress_dialog(self, exec_dialog: bool = True):
        if self.doc is None or self.ocr_busy():
            return None
        return self._run_dialog(CompressDialog(self.doc, self._path, self), exec_dialog)

    def export_images_dialog(self, pages: list[int] | None = None, exec_dialog: bool = True):
        if self.doc is None or self.ocr_busy():
            return None
        pages = self.thumbs.selected_rows() if pages is None else pages
        return self._run_dialog(ExportImagesDialog(self.doc, self._path, pages, self), exec_dialog)

    def export_word_dialog(self, pages: list[int] | None = None, exec_dialog: bool = True):
        if self.doc is None or self.ocr_busy():
            return None
        pages = self.thumbs.selected_rows() if pages is None else pages
        return self._run_dialog(ExportWordDialog(self.doc, self._path, pages, self), exec_dialog)

    def run_assemble(self, fn, ok_msg, with_progress: bool = False) -> bool:
        """Crea archivos nuevos en segundo plano; el documento abierto no cambia."""
        if self.ocr_busy():
            return False
        w = AssembleWorker(fn, ok_msg, self, with_progress=with_progress)
        w.succeeded.connect(lambda m: self._assemble_end(m))
        w.failed.connect(lambda m: (self._assemble_end("No se creó ningún archivo."),
                                    QMessageBox.warning(self, "No se pudo completar", m)))
        w.cancelled.connect(lambda: self._assemble_end(
            "Exportación cancelada; no se dejaron archivos a medias."))
        w.progress.connect(lambda d, t: (self.ocr_bar.setRange(0, t), self.ocr_bar.setValue(d)))
        self._assemble_worker = w
        self.set_tool(None)
        self.ocr_bar.setRange(0, 0)
        self.ocr_bar.setFormat("Exportando %v/%m" if with_progress else "Creando archivo…")
        self.ocr_bar.show()
        if with_progress:
            self.ocr_cancel.setText("Cancelar")
            self.ocr_cancel.setEnabled(True)
            self.ocr_cancel.show()
        self._update_state()
        w.start()
        return True

    def _assemble_end(self, msg: str) -> None:
        w, self._assemble_worker = self._assemble_worker, None
        if w is not None:
            w.wait()
            w.deleteLater()
        self.ocr_bar.hide()
        self.ocr_cancel.hide()
        self.ocr_cancel.setText("Cancelar OCR")
        self._update_state()
        self.statusBar().showMessage(msg, 10000)
