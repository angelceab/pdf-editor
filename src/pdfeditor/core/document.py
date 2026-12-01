"""DocumentService: apertura, render y guardado sobre PyMuPDF (T-001)."""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from . import pages as _pg
from .history import History
from .errors import NoDocumentError, PdfOpenError, PdfPasswordRequired, PdfSaveError


@dataclass(frozen=True)
class RenderedPage:
    width: int
    height: int
    stride: int
    samples: bytes  # RGB888


class DocumentService:
    def __init__(self) -> None:
        self._doc: pymupdf.Document | None = None
        self._path: Path | None = None
        self._lock = threading.RLock()
        self._modified = False
        self.repaired = False
        self._history = History()
        self._password: str | None = None

    # ---- ciclo de vida ------------------------------------------------
    def open(self, path: str, password: str | None = None) -> None:
        p = Path(path)
        if not p.is_file():
            raise PdfOpenError(f"No existe el archivo: {p}")
        try:
            doc = pymupdf.open(str(p), filetype="pdf")  # no carga páginas
        except Exception as exc:
            raise PdfOpenError(f"Archivo PDF dañado o no válido: {exc}") from exc
        if doc.page_count == 0:
            doc.close()
            raise PdfOpenError("El PDF no contiene páginas legibles.")
        encrypted = bool(doc.needs_pass)
        if encrypted:
            if not password or not doc.authenticate(password):
                doc.close()
                raise PdfPasswordRequired(
                    "Contraseña incorrecta." if password else "El documento requiere contraseña.")
        with self._lock:
            self.close()
            self._doc, self._path = doc, p
            self._modified = False
            self._password = password if encrypted else None
            self._history.clear()
            self.repaired = bool(doc.is_repaired)

    def close(self) -> None:
        with self._lock:
            if self._doc is not None:
                self._doc.close()
            self._doc, self._path, self._modified = None, None, False
            self._password = None
            self._history.clear()
            pymupdf.TOOLS.store_shrink(100)  # QA-002: liberar caché de MuPDF

    def _require(self) -> pymupdf.Document:
        if self._doc is None:
            raise NoDocumentError("No hay documento abierto.")
        return self._doc

    # ---- lectura -------------------------------------------------------
    @property
    def page_count(self) -> int:
        return self._doc.page_count if self._doc is not None else 0

    def page_size(self, index: int) -> tuple[float, float]:
        with self._lock:
            r = self._require()[index].rect  # rect ya considera /Rotate
            return (r.width, r.height)

    def render_page(self, index: int, zoom: float) -> RenderedPage:
        if zoom <= 0:
            raise ValueError("zoom debe ser > 0")
        with self._lock:
            doc = self._require()
            if not 0 <= index < doc.page_count:
                raise IndexError(index)
            pix = doc[index].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            return RenderedPage(pix.width, pix.height, pix.stride, bytes(pix.samples))

    @property
    def is_modified(self) -> bool:
        return self._modified

    @property
    def has_signatures(self) -> bool:
        with self._lock:
            doc = self._doc
            if doc is None:
                return False
            if doc.get_sigflags() > 0:
                return True
            for page in doc:
                for w in page.widgets(types=[pymupdf.PDF_WIDGET_TYPE_SIGNATURE]):
                    return True
            return False

    # ---- páginas (mutaciones: solo desde un hilo) ----------------------
    def _run(self, cmd) -> None:
        with self._lock:
            doc = self._require()
            self._history.execute(cmd, doc)
            self._modified = True

    def _check(self, index: int) -> None:
        if not 0 <= index < self.page_count:
            raise IndexError(index)

    def rotate_pages(self, indexes: list[int], degrees: int) -> None:
        for i in indexes:
            self._check(i)
        self._run(_pg.RotatePages(indexes, degrees))

    def rotate_page(self, index: int, degrees: int) -> None:
        self._check(index)
        self._run(_pg.RotatePage(index, degrees))

    def delete_pages(self, indexes: list[int]) -> None:
        for i in indexes:
            self._check(i)
        self._run(_pg.DeletePages(indexes))

    def insert_blank_page(self, index: int, size=None) -> None:
        self._run(_pg.InsertBlankPage(max(0, index), size))

    def insert_pages_from(self, path: str, at: int) -> None:
        self._run(_pg.InsertPagesFrom(path, max(0, at)))

    def move_page(self, src: int, dst: int) -> None:
        self._check(src)
        self._check(dst)
        self._run(_pg.MovePage(src, dst))

    def undo(self) -> bool:
        with self._lock:
            ok = self._doc is not None and self._history.undo(self._doc)
            self._modified = self._modified or ok
            return ok

    def redo(self) -> bool:
        with self._lock:
            ok = self._doc is not None and self._history.redo(self._doc)
            self._modified = self._modified or ok
            return ok

    @property
    def can_undo(self) -> bool:
        return self._history.can_undo

    @property
    def can_redo(self) -> bool:
        return self._history.can_redo

    # ---- guardado
    def _encrypt_opts(self) -> dict:
        """QA-001: la copia de un PDF cifrado se vuelve a cifrar (AES-256)."""
        if self._password is None:
            return {}
        return dict(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=self._password,
                    owner_pw=self._password, permissions=self._doc.permissions)
    def save_as(self, path: str, overwrite: bool = False) -> None:
        with self._lock:
            doc = self._require()
            dst = Path(path)
            same = self._path is not None and dst.exists() and os.path.samefile(dst, self._path)
            if same and not overwrite:
                raise PdfSaveError("No se sobrescribe el original sin overwrite=True.")
            try:
                if same and doc.can_save_incrementally():
                    doc.saveIncr()
                else:
                    tmp = dst.with_suffix(dst.suffix + ".tmp")
                    doc.save(str(tmp), garbage=0, **self._encrypt_opts())
                    os.replace(tmp, dst)
            except Exception as exc:
                raise PdfSaveError(f"No se pudo guardar: {exc}") from exc
            self._modified = False
