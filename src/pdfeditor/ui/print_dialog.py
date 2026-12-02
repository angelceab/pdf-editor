"""Impresión (T-205): diálogo del sistema, vista previa y trabajo en segundo plano.

render_to_printer() pinta las páginas pedidas en un QPrinter: cada página se rasteriza
con DocumentService.render_page a la resolución de la impresora (máx. MAX_DPI), se
orienta igual que la página del PDF y se ajusta al área imprimible (o a tamaño real).
QPainter sobre QPrinter es válido fuera del hilo de la GUI, así que PrintWorker lo
ejecuta en un QThread y la interfaz no se bloquea.
"""
from __future__ import annotations

from typing import Callable, Iterable

from PySide6.QtCore import QRectF, QThread, Signal
from PySide6.QtGui import QImage, QPageLayout, QPainter
from PySide6.QtPrintSupport import QAbstractPrintDialog, QPrintDialog, QPrinter

MAX_DPI = 300
PREVIEW_DPI = 96


class PrintCancelled(Exception):
    pass


def pages_from_dialog(printer: QPrinter, page_count: int, current: int,
                      selection: list[int]) -> list[int]:
    """Índices (base 0) según el rango elegido en QPrintDialog."""
    mode = printer.printRange()
    if mode == QPrinter.PrintRange.CurrentPage:
        return [current]
    if mode == QPrinter.PrintRange.Selection and selection:
        return sorted(selection)
    if mode == QPrinter.PrintRange.PageRange and printer.fromPage() > 0:
        a = max(1, printer.fromPage())
        b = min(page_count, printer.toPage() or page_count)
        return list(range(a - 1, b))
    return list(range(page_count))


def _qimage(rp) -> QImage:
    return QImage(rp.samples, rp.width, rp.height, rp.stride, QImage.Format.Format_RGB888).copy()


def render_to_printer(doc, printer: QPrinter, pages: Iterable[int], fit: bool = True,
                      dpi: int | None = None, progress: Callable[[int, int], None] | None = None,
                      cancel: Callable[[], bool] | None = None) -> int:
    pages = list(pages)
    if not pages:
        return 0
    dpi = min(dpi or printer.resolution() or MAX_DPI, MAX_DPI)
    painter = QPainter()
    started = False
    try:
        for n, i in enumerate(pages, 1):
            if cancel and cancel():
                raise PrintCancelled()
            w_pt, h_pt = doc.page_size(i)
            printer.setPageOrientation(QPageLayout.Orientation.Landscape if w_pt > h_pt
                                       else QPageLayout.Orientation.Portrait)
            if not started:
                if not painter.begin(printer):
                    raise RuntimeError("No se pudo iniciar la impresión.")
                started = True
            elif not printer.newPage():
                raise RuntimeError("La impresora rechazó una página nueva.")
            img = _qimage(doc.render_page(i, dpi / 72.0))
            area = printer.pageRect(QPrinter.Unit.DevicePixel)
            target_w, target_h = area.width(), area.height()
            res = printer.resolution()
            if fit:
                s = min(target_w / w_pt, target_h / h_pt)
            else:  # tamaño real, recortado al área imprimible si no cabe
                s = res / 72.0
            w, h = w_pt * s, h_pt * s
            x, y = (target_w - w) / 2 if fit else 0, (target_h - h) / 2 if fit else 0
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(QRectF(x, y, w, h), img)
            if progress:
                progress(n, len(pages))
    except PrintCancelled:
        if started:
            printer.abort()
        raise
    finally:
        if painter.isActive():
            painter.end()
    return len(pages)


class PrintWorker(QThread):
    progress = Signal(int, int)
    succeeded = Signal(int)
    cancelled = Signal()
    failed = Signal(str)

    def __init__(self, doc, printer: QPrinter, pages: list[int], fit: bool = True, parent=None):
        super().__init__(parent)
        self.doc, self.printer, self.pages, self.fit = doc, printer, pages, fit
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            n = render_to_printer(self.doc, self.printer, self.pages, self.fit,
                                  progress=self.progress.emit, cancel=lambda: self._cancel)
        except PrintCancelled:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001 - se informa al usuario
            self.failed.emit(str(exc) or type(exc).__name__)
        else:
            self.succeeded.emit(n)


def make_print_dialog(printer: QPrinter, page_count: int, has_selection: bool, parent=None):
    dlg = QPrintDialog(printer, parent)
    dlg.setWindowTitle("Imprimir")
    opts = (QAbstractPrintDialog.PrintDialogOption.PrintPageRange
            | QAbstractPrintDialog.PrintDialogOption.PrintCurrentPage
            | QAbstractPrintDialog.PrintDialogOption.PrintToFile
            | QAbstractPrintDialog.PrintDialogOption.PrintShowPageSize)
    if has_selection:
        opts |= QAbstractPrintDialog.PrintDialogOption.PrintSelection
    dlg.setOptions(opts)
    dlg.setMinMax(1, max(1, page_count))
    printer.setFromTo(0, 0)
    return dlg


PREVIEW_LIMIT = 30  # la vista previa se genera en el hilo de la GUI: limitarla


class PrintPreviewDialog:
    """Vista previa con «Ajustar al papel»; «Imprimir…» abre el flujo normal en segundo plano."""

    def __new__(cls, doc, pages: list[int], fit: bool, parent=None):
        from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout,
                                       QLabel, QVBoxLayout)
        from PySide6.QtPrintSupport import QPrintPreviewWidget

        dlg = QDialog(parent)
        dlg.setWindowTitle("Vista previa de impresión")
        dlg.resize(820, 900)
        printer = QPrinter(QPrinter.PrinterMode.ScreenResolution)
        shown = pages[:PREVIEW_LIMIT]
        preview = QPrintPreviewWidget(printer, dlg)
        dlg.fit_box = QCheckBox("Ajustar al papel", checked=fit)
        preview.paintRequested.connect(
            lambda p: render_to_printer(doc, p, shown, dlg.fit_box.isChecked(), dpi=PREVIEW_DPI))
        dlg.fit_box.toggled.connect(lambda _: preview.updatePreview())
        info = QLabel(f"{len(pages)} página(s)" + (f"; se muestran las primeras {PREVIEW_LIMIT}"
                                                   if len(pages) > PREVIEW_LIMIT else ""))
        buttons = QDialogButtonBox()
        dlg.print_button = buttons.addButton("Imprimir…", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Cerrar", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        top = QHBoxLayout()
        top.addWidget(dlg.fit_box)
        top.addStretch()
        top.addWidget(info)
        lay = QVBoxLayout(dlg)
        lay.addLayout(top)
        lay.addWidget(preview, 1)
        lay.addWidget(buttons)
        dlg.preview, dlg.preview_printer, dlg.shown_pages = preview, printer, shown
        preview.fitToWidth()
        return dlg
