"""Exportar a Word (.docx) con pdf2docx (MIT), sin red (T-203).

Conserva texto, tablas e imágenes e intenta mantener el diseño; en PDFs complejos el formato
puede variar (DOCX_NOTICE). Página a página con progress(hechas, total) y cancel(); al cancelar
no queda ningún archivo. Nunca sobrescribe salvo overwrite=True. pdf2docx se importa al usarlo
para no frenar el arranque. Las páginas solo-imagen (escaneadas sin OCR) salen como imagen.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from .assemble import _check_dst, _open, parse_ranges
from .errors import PdfError, PdfSaveError
from .export import ExportCancelled

DOCX_NOTICE = ("La exportación a Word conserva el texto e intenta mantener el diseño; "
               "en PDFs complejos el formato puede variar.")


class DocxUnavailable(PdfError):
    """No está disponible el conversor a Word."""


def _converter():
    try:
        from pdf2docx import Converter
    except Exception as exc:  # noqa: BLE001
        raise DocxUnavailable(f"El conversor a Word no está disponible: {exc}") from exc
    return Converter


def export_docx(src, dst, spec: str | None = None, overwrite: bool = False,
                progress=None, cancel=None) -> Path:
    dst = Path(dst)
    if dst.suffix.lower() != ".docx":
        raise ValueError("El archivo de salida debe terminar en .docx.")
    Converter = _converter()
    doc, path, own = _open(src)
    try:
        _check_dst(dst, [path], overwrite)
        pages = parse_ranges(spec, doc.page_count) if spec else list(range(doc.page_count))
        lock = getattr(src, "_lock", None)
        if lock is not None:
            with lock:
                data = doc.tobytes(garbage=0)  # copia sin cifrar con los cambios sin guardar
        else:
            data = doc.tobytes(garbage=0)
    finally:
        if own:
            doc.close()

    tmp = dst.with_suffix(".docx.tmp")
    level = logging.root.level
    logging.root.setLevel(logging.WARNING)  # pdf2docx escribe INFO por página
    cv = Converter(stream=data)
    try:
        settings = cv.default_settings
        settings.update(raw_exceptions=False, ignore_page_error=True, multi_processing=False)
        cv.load_pages(pages=pages)
        cv.parse_document(**settings)
        todo = [p for p in cv.pages if not p.skip_parsing]
        total = len(todo) + 1
        for n, page in enumerate(todo, 1):
            if cancel and cancel():
                raise ExportCancelled("Exportación cancelada.")
            try:
                page.parse(**settings)
            except Exception as exc:  # noqa: BLE001 - página difícil: se omite, no se aborta
                logging.warning("Página %d no convertida: %s", page.id + 1, exc)
            if progress:
                progress(n, total)
        if cancel and cancel():
            raise ExportCancelled("Exportación cancelada.")
        dst.parent.mkdir(parents=True, exist_ok=True)
        with open(tmp, "wb") as fh:
            cv.make_docx(fh, **settings)
        os.replace(tmp, dst)
        if progress:
            progress(total, total)
        return dst
    except ExportCancelled:
        raise
    except Exception as exc:
        raise PdfSaveError(f"No se pudo exportar a Word: {exc}") from exc
    finally:
        tmp.unlink(missing_ok=True)
        cv.close()
        logging.root.setLevel(level)
