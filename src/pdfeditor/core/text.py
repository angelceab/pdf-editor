"""Modelo de texto: spans por página (T-101).

    spans = extract_spans(document_service, page) -> list[TextSpan]

Coordenadas en puntos PDF:
  - bbox / origin: espacio de la página sin rotar (el que usan la edición y la redacción).
  - view_bbox: mismo rectángulo en el espacio visible (con /Rotate aplicado), que es el
    de page_size() y render_page(); la UI solo multiplica por zoom.
Solo se lee la página pedida.
"""
from __future__ import annotations

from dataclasses import dataclass

import pymupdf

_BOLD, _ITALIC, _MONO, _SERIF = 16, 2, 8, 4


@dataclass(frozen=True)
class TextSpan:
    page: int
    block: int
    line: int
    index: int
    text: str
    font: str
    size: float
    color: tuple[float, float, float]
    flags: int
    bbox: tuple[float, float, float, float]
    origin: tuple[float, float]
    view_bbox: tuple[float, float, float, float]
    direction: tuple[float, float]

    @property
    def bold(self) -> bool:
        return bool(self.flags & _BOLD)

    @property
    def italic(self) -> bool:
        return bool(self.flags & _ITALIC)

    @property
    def id(self) -> str:
        return f"{self.page}:{self.block}:{self.line}:{self.index}"


def _rgb(srgb: int) -> tuple[float, float, float]:
    return (((srgb >> 16) & 255) / 255, ((srgb >> 8) & 255) / 255, (srgb & 255) / 255)


def extract_spans(svc, page: int) -> list[TextSpan]:
    if not 0 <= page < svc.page_count:
        raise IndexError(page)
    with svc._lock:
        pg = svc._require()[page]
        rot = pg.rotation_matrix
        data = pg.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE
                           | pymupdf.TEXT_MEDIABOX_CLIP)
    out: list[TextSpan] = []
    for bi, b in enumerate(data["blocks"]):
        if b.get("type") != 0:
            continue
        for li, ln in enumerate(b["lines"]):
            for si, s in enumerate(ln["spans"]):
                if not s["text"].strip():
                    continue
                r = pymupdf.Rect(s["bbox"])
                out.append(TextSpan(
                    page, bi, li, si, s["text"], s["font"], round(s["size"], 2),
                    _rgb(s["color"]), s["flags"], tuple(r), tuple(s["origin"]),
                    tuple((r * rot).normalize()), tuple(ln["dir"])))
    return out


def page_text(svc, page: int) -> str:
    return " ".join(s.text for s in extract_spans(svc, page))
