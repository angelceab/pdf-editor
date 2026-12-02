"""Unir, dividir y extraer páginas a PDFs nuevos (T-201).

- Nunca escribe sobre un archivo existente salvo overwrite=True, y nunca sobre un origen.
- Copia las páginas tal cual (sin rasterizar): contenido, anotaciones y enlaces internos.
- Conserva los marcadores (TOC) de las páginas incluidas, con los números reubicados.
- Las fuentes pueden ser rutas, (ruta, contraseña) o un DocumentService abierto (incluye
  cambios sin guardar). La salida no se cifra.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pymupdf

from .errors import PdfOpenError, PdfPasswordRequired, PdfSaveError

_PART = re.compile(r"^\s*(\d*)\s*(-?)\s*(\d*)\s*$")


def parse_ranges(spec: str, page_count: int) -> list[int]:
    """'1-3,5,8-' -> índices 0-based en el orden dado. '-3' = 1-3; '8-' = 8 hasta el final."""
    if not spec or not spec.strip():
        raise ValueError("Indica un rango de páginas, por ejemplo 1-3,5,8-.")
    out: list[int] = []
    for part in spec.split(","):
        m = _PART.match(part)
        if not m or not (m.group(1) or m.group(3)) or (not m.group(2) and not m.group(1)):
            raise ValueError(f"Rango no válido: '{part.strip()}'. Usa por ejemplo 1-3,5,8-.")
        a = int(m.group(1)) if m.group(1) else 1
        b = (int(m.group(3)) if m.group(3) else page_count) if m.group(2) else a
        if a < 1 or b < 1 or a > page_count or b > page_count:
            raise ValueError(f"'{part.strip()}' está fuera del documento (1-{page_count}).")
        if a > b:
            raise ValueError(f"'{part.strip()}': el inicio es mayor que el final.")
        out.extend(range(a - 1, b))
    return out


def _open(src) -> tuple[pymupdf.Document, Path | None, bool]:
    """Devuelve (doc, ruta de origen, hay que cerrarlo)."""
    if hasattr(src, "_require"):  # DocumentService
        return src._require(), getattr(src, "_path", None), False
    path, pw = (src if isinstance(src, tuple) else (src, None))
    try:
        doc = pymupdf.open(str(path))
    except Exception as exc:
        raise PdfOpenError(f"No se pudo abrir {path}: {exc}") from exc
    if doc.needs_pass and not doc.authenticate(pw or ""):
        doc.close()
        raise PdfPasswordRequired(f"{Path(path).name} requiere contraseña.")
    return doc, Path(path), True


def _check_dst(dst: Path, sources, overwrite: bool) -> None:
    for s in sources:
        if s is not None and dst.exists() and Path(s).exists() and os.path.samefile(dst, s):
            raise PdfSaveError(f"La salida {dst.name} es uno de los archivos de origen.")
    if dst.exists() and not overwrite:
        raise PdfSaveError(f"{dst.name} ya existe; elige otro nombre.")


def _write(out: pymupdf.Document, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    try:
        out.save(str(tmp), garbage=3, deflate=True)
        os.replace(tmp, dst)
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        raise PdfSaveError(f"No se pudo guardar {dst.name}: {exc}") from exc


def _append(out: pymupdf.Document, doc: pymupdf.Document, pages: list[int], toc: list) -> None:
    """Copia `pages` de doc al final de out y añade a toc sus marcadores reubicados."""
    base = out.page_count
    where: dict[int, int] = {}
    # tramos consecutivos -> menos llamadas y enlaces internos preservados dentro del tramo
    i = 0
    while i < len(pages):
        j = i
        while j + 1 < len(pages) and pages[j + 1] == pages[j] + 1:
            j += 1
        out.insert_pdf(doc, from_page=pages[i], to_page=pages[j], links=True, annots=True)
        i = j + 1
    for k, p in enumerate(pages):
        where.setdefault(p, base + k + 1)
    min_lvl = None
    for lvl, title, page, *_ in doc.get_toc(simple=True):
        if page - 1 in where:
            min_lvl = lvl if min_lvl is None else min(min_lvl, lvl)
    last = toc[-1][0] if toc else 0
    for lvl, title, page, *_ in doc.get_toc(simple=True):
        if page - 1 in where:
            lvl = lvl - min_lvl + 1
            lvl = min(lvl, last + 1)  # set_toc exige saltos de nivel de 1 en 1
            toc.append([lvl, title, where[page - 1]])
            last = lvl


def _build(parts, dst, overwrite) -> Path:
    dst = Path(dst)
    opened = [_open(src) for src, _ in parts]
    try:
        _check_dst(dst, [p for _, p, _ in opened], overwrite)
        out = pymupdf.open()
        toc: list = []
        for (doc, _, _), (_, pages) in zip(opened, parts):
            sel = list(range(doc.page_count)) if pages is None else pages
            _append(out, doc, sel, toc)
        if toc:
            out.set_toc(toc)
        _write(out, dst)
        out.close()
        return dst
    finally:
        for doc, _, own in opened:
            if own:
                doc.close()


def merge(sources, dst, overwrite: bool = False) -> Path:
    """Une los PDFs en el orden dado. Cada fuente: ruta, (ruta, contraseña) o DocumentService."""
    if len(sources) < 2:
        raise ValueError("Elige al menos dos PDFs para unir.")
    return _build([(s, None) for s in sources], dst, overwrite)


def extract(src, spec: str, dst, overwrite: bool = False) -> Path:
    doc, _, own = _open(src)
    try:
        pages = parse_ranges(spec, doc.page_count)
    finally:
        if own:
            doc.close()
    return _build([(src, pages)], dst, overwrite)


def _split(src, groups, out_dir, stem, overwrite) -> list[Path]:
    out_dir = Path(out_dir)
    dsts = [out_dir / f"{stem}_{n:0{len(str(len(groups)))}d}.pdf" for n in range(1, len(groups) + 1)]
    for d in dsts:  # validar todo antes de escribir nada
        if d.exists() and not overwrite:
            raise PdfSaveError(f"{d.name} ya existe; elige otra carpeta o nombre.")
    return [_build([(src, g)], d, overwrite) for g, d in zip(groups, dsts)]


def split_ranges(src, specs: list[str], out_dir, stem: str = "parte",
                 overwrite: bool = False) -> list[Path]:
    """Un PDF por cada rango de `specs` (p. ej. ['1-3', '4-', '2,7'])."""
    doc, _, own = _open(src)
    try:
        groups = [parse_ranges(s, doc.page_count) for s in specs]
    finally:
        if own:
            doc.close()
    if not groups:
        raise ValueError("Indica al menos un rango.")
    return _split(src, groups, out_dir, stem, overwrite)


def split_every(src, n: int, out_dir, stem: str = "parte", overwrite: bool = False) -> list[Path]:
    if n < 1:
        raise ValueError("El número de páginas por parte debe ser 1 o más.")
    doc, _, own = _open(src)
    total = doc.page_count
    if own:
        doc.close()
    groups = [list(range(a, min(a + n, total))) for a in range(0, total, n)]
    return _split(src, groups, out_dir, stem, overwrite)
