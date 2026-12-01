"""Comandos de página reversibles sobre pymupdf.Document (T-003)."""
from __future__ import annotations

import pymupdf

A4 = (595.0, 842.0)


def _move(doc: pymupdf.Document, src: int, dst: int) -> None:
    """Mueve la página src para que quede en el índice final dst."""
    if src == dst:
        return
    if dst > src:
        to = dst + 1
        doc.move_page(src, -1 if to >= doc.page_count else to)
    else:
        doc.move_page(src, dst)


class RotatePage:
    def __init__(self, index: int, degrees: int) -> None:
        if degrees % 90:
            raise ValueError("La rotación debe ser múltiplo de 90.")
        self.index, self.degrees, self._old = index, degrees, 0

    def do(self, doc):
        page = doc[self.index]
        self._old = page.rotation
        page.set_rotation((self._old + self.degrees) % 360)

    def undo(self, doc):
        doc[self.index].set_rotation(self._old)


class RotatePages:
    """Rotación de varias páginas en un solo paso de deshacer."""

    def __init__(self, indexes: list[int], degrees: int) -> None:
        self._cmds = [RotatePage(i, degrees) for i in sorted(set(indexes))]

    def do(self, doc):
        for c in self._cmds:
            c.do(doc)

    def undo(self, doc):
        for c in reversed(self._cmds):
            c.undo(doc)


class DeletePages:
    def __init__(self, indexes: list[int]) -> None:
        self.indexes = sorted(set(indexes))
        self._backup: pymupdf.Document | None = None

    def do(self, doc):
        if not self.indexes:
            return
        if len(self.indexes) >= doc.page_count:
            raise ValueError("No se pueden eliminar todas las páginas.")
        bk = pymupdf.open()
        for i in self.indexes:
            bk.insert_pdf(doc, from_page=i, to_page=i)
        self._backup = bk
        doc.delete_pages(self.indexes)

    def undo(self, doc):
        for k, i in enumerate(self.indexes):  # ascendente: índices originales
            doc.insert_pdf(self._backup, from_page=k, to_page=k, start_at=i)


class InsertBlankPage:
    def __init__(self, index: int, size: tuple[float, float] | None = None) -> None:
        self.index, self.size = index, size or A4

    def do(self, doc):
        w, h = self.size
        doc.new_page(pno=self.index if self.index < doc.page_count else -1, width=w, height=h)
        self._at = min(self.index, doc.page_count - 1)

    def undo(self, doc):
        doc.delete_page(self._at)


class InsertPagesFrom:
    def __init__(self, path: str, at: int) -> None:
        self.path, self.at, self._n = path, at, 0

    def do(self, doc):
        try:
            src = pymupdf.open(self.path, filetype="pdf")
        except Exception as exc:
            from .errors import PdfOpenError
            raise PdfOpenError(f"No se pudo abrir el PDF origen: {exc}") from exc
        if src.needs_pass:
            src.close()
            from .errors import PdfPasswordRequired
            raise PdfPasswordRequired("El PDF origen requiere contraseña.")
        at = min(self.at, doc.page_count)
        self._n, self._at = src.page_count, at
        doc.insert_pdf(src, start_at=at if at < doc.page_count else -1)
        src.close()

    def undo(self, doc):
        doc.delete_pages(range(self._at, self._at + self._n))


class MovePage:
    def __init__(self, src: int, dst: int) -> None:
        self.src, self.dst = src, dst

    def do(self, doc):
        _move(doc, self.src, self.dst)

    def undo(self, doc):
        _move(doc, self.dst, self.src)
