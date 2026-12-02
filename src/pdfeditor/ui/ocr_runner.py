"""OCR en segundo plano con progreso y cancelación (T-106).

Procesa página a página en un QThread (core.ocr.ocr_pages) para poder informar del
progreso y detenerse entre páginas. Cancelar deshace las páginas ya procesadas, así
el documento queda exactamente como estaba. La UI sigue respondiendo mientras tanto.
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
        done: list[int] = []
        words = 0
        try:
            td = core_ocr.find_tessdata(self.tessdata)
            for n, i in enumerate(self.pages, 1):
                if self._cancel:
                    break
                words += core_ocr.ocr_pages(self.doc, [i], language=self.language,
                                            tessdata=td, force=True)
                done.append(i)
                self.progress.emit(n, len(self.pages))
        except core_ocr.OcrUnavailable as exc:
            self._rollback(done)
            self.failed.emit(f"No se encontraron los modelos de OCR.\n\n{exc}")
            return
        except Exception as exc:  # noqa: BLE001 - se informa al usuario
            self._rollback(done)
            self.failed.emit(str(exc) or type(exc).__name__)
            return
        if self._cancel:
            self._rollback(done)
            self.cancelled.emit()
        else:
            self.succeeded.emit(done, words)

    def _rollback(self, done: list[int]) -> None:
        for _ in done:
            self.doc.undo()
