"""Comprimir PDF y exportar páginas a imágenes (T-202).

- compress: 'sin_perdida' (limpia objetos y recomprime streams; el render no cambia),
  'media' (imágenes a 150 ppp JPEG q75) y 'fuerte' (96 ppp JPEG q60). Trabaja sobre una copia:
  el documento abierto y el archivo original no se tocan. Informa tamaño antes y después.
- export_images: PNG/JPG página a página (no carga todas a la vez), con ppp y rango.
Ninguna función sobrescribe archivos existentes salvo overwrite=True.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from .assemble import _check_dst, _open, parse_ranges
from .errors import PdfSaveError

LEVELS = {
    "sin_perdida": None,
    "media": dict(dpi_threshold=165, dpi_target=150, quality=75),
    "fuerte": dict(dpi_threshold=110, dpi_target=96, quality=60),
}


class ExportCancelled(PdfSaveError):
    """Exportación cancelada; se borraron los archivos parciales."""


@dataclass(frozen=True)
class CompressResult:
    path: Path
    before: int  # bytes
    after: int

    @property
    def saved_pct(self) -> float:
        return 0.0 if not self.before else round(100 * (1 - self.after / self.before), 1)


def _size_before(doc, path) -> int:
    if path is not None and Path(path).is_file():
        return Path(path).stat().st_size
    return len(doc.tobytes(garbage=0))


def compress(src, dst, level: str = "sin_perdida", overwrite: bool = False) -> CompressResult:
    if level not in LEVELS:
        raise ValueError(f"Nivel desconocido: {level}. Usa: {', '.join(LEVELS)}.")
    dst = Path(dst)
    doc, path, own = _open(src)
    try:
        _check_dst(dst, [path], overwrite)
        before = _size_before(doc, path)
        work = pymupdf.open("pdf", doc.tobytes(garbage=0))  # copia: no tocar el abierto
    finally:
        if own:
            doc.close()
    try:
        opts = LEVELS[level]
        if opts:
            work.rewrite_images(**opts, lossy=True, lossless=True, bitonal=False,
                                color=True, gray=True)
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(dst.suffix + ".tmp")
        work.save(str(tmp), garbage=4, deflate=True, deflate_images=True, deflate_fonts=True,
                  use_objstms=1)
        os.replace(tmp, dst)
    except PdfSaveError:
        raise
    except Exception as exc:
        dst.with_suffix(dst.suffix + ".tmp").unlink(missing_ok=True)
        raise PdfSaveError(f"No se pudo comprimir: {exc}") from exc
    finally:
        work.close()
    return CompressResult(dst, before, dst.stat().st_size)


def export_images(src, out_dir, fmt: str = "png", dpi: int = 150, spec: str | None = None,
                  stem: str = "pagina", jpg_quality: int = 90, overwrite: bool = False,
                  progress=None, cancel=None) -> list[Path]:
    fmt = fmt.lower().replace("jpeg", "jpg")
    if fmt not in ("png", "jpg"):
        raise ValueError("Formato no soportado: usa png o jpg.")
    if not 18 <= dpi <= 1200:
        raise ValueError("Los ppp deben estar entre 18 y 1200.")
    out_dir = Path(out_dir)
    doc, _, own = _open(src)
    try:
        pages = parse_ranges(spec, doc.page_count) if spec else list(range(doc.page_count))
        w = len(str(doc.page_count))
        dsts = [out_dir / f"{stem}_{p + 1:0{w}d}.{fmt}" for p in pages]
        for d in dsts:
            if d.exists() and not overwrite:
                raise PdfSaveError(f"{d.name} ya existe; elige otra carpeta o nombre.")
        out_dir.mkdir(parents=True, exist_ok=True)
        done: list[Path] = []
        try:
            for n, (p, d) in enumerate(zip(pages, dsts), 1):
                if cancel and cancel():
                    raise ExportCancelled("Exportación cancelada.")
                lock = getattr(src, "_lock", None)
                if lock is not None:
                    with lock:
                        pix = doc[p].get_pixmap(dpi=dpi, alpha=False)
                else:
                    pix = doc[p].get_pixmap(dpi=dpi, alpha=False)
                if fmt == "png":
                    pix.save(str(d))
                else:
                    pix.save(str(d), jpg_quality=jpg_quality)
                pix = None
                done.append(d)
                if progress:
                    progress(n, len(pages))
        except BaseException:
            for d in done:
                d.unlink(missing_ok=True)
            raise
        return done
    finally:
        if own:
            doc.close()
