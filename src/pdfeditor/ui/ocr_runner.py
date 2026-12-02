"""OCR en segundo plano con progreso y cancelación (T-106, T-109).

Una sola llamada a core.ocr.ocr_pages(progress, cancel) en un QThread: es un único
paso de deshacer y, al cancelar, el motor restaura las páginas (OcrCancelled).
La UI sigue respondiendo porque el motor libera el bloqueo entre páginas.
"""
from __future__ import annotations

from PySide6.QtCore import QThread, Signal

from ..core import ocr as core_ocr


class OcrWorker(QThread):
    progress = Signal(int, int)          # páginas hechas, total
    succeeded = Signal(list, int)        # páginas procesadas, nº de palabras
    cancelled = Signal()
    failed = Signal(str)

    def __init__(self, doc, pages: list[int], language: str = "spa+eng",
                 tessdata: str | None = None, parent=None):
        super().__init__(parent)
        self.doc, self.pages, self.language, self.tessdata = doc, list(pages), language, tessdata
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            words = core_ocr.ocr_pages(self.doc, self.pages, language=self.language,
                                       tessdata=self.tessdata, force=True,
                                       progress=self.progress.emit,
                                       cancel=lambda: self._cancel)
        except core_ocr.OcrCancelled:
            self.cancelled.emit()
        except core_ocr.OcrUnavailable as exc:
            self.failed.emit(f"No se encontraron los modelos de OCR.\n\n{exc}")
        except Exception as exc:  # noqa: BLE001 - se informa al usuario
            self.failed.emit(str(exc) or type(exc).__name__)
        else:
            self.succeeded.emit(self.pages, words)
