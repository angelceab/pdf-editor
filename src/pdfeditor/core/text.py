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
    ocr: bool = False  # texto invisible (render mode 3): capa OCR, propia o de otro programa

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


def _invisible(s: dict) -> bool:
    cf = s.get("char_flags")
    if cf is not None:
        return not cf & (16 | 32)  # ni relleno ni trazo
    return s.get("alpha", 255) == 0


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
                    tuple((r * rot).normalize()), tuple(ln["dir"]), _invisible(s)))
    return out


def page_text(svc, page: int) -> str:
    return " ".join(s.text for s in extract_spans(svc, page))


# ---- edición y borrado de texto existente (T-102) --------------------------
#
#   res = edit_span(document_service, span, "nuevo texto") -> EditResult
#   res = delete_span(document_service, span)
#
# Se redacta solo el texto del span (imágenes y vectores intactos) y se reinserta
# en el mismo origen con la fuente original si contiene los glifos necesarios;
# si no, con la base14 equivalente (EditResult.substituted=True, la UI debe avisar).
# Cada edición es un paso de undo/redo; undo restaura la página idéntica.

_BASE14 = {
    "helvetica": "helv", "helvetica-bold": "hebo", "helvetica-oblique": "heit",
    "helvetica-boldoblique": "hebi", "times-roman": "tiro", "times-bold": "tibo",
    "times-italic": "tiit", "times-bolditalic": "tibi", "courier": "cour",
    "courier-bold": "cobo", "courier-oblique": "coit", "courier-boldoblique": "cobi",
    "symbol": "symb", "zapfdingbats": "zadb",
}


@dataclass(frozen=True)
class EditResult:
    font: str
    substituted: bool


def _fallback(flags: int) -> str:
    bold, ital = bool(flags & _BOLD), bool(flags & _ITALIC)
    if flags & _MONO:
        fam = ("cour", "cobo", "coit", "cobi")
    elif flags & _SERIF:
        fam = ("tiro", "tibo", "tiit", "tibi")
    else:
        fam = ("helv", "hebo", "heit", "hebi")
    return fam[bold + 2 * ital]


def _norm(font: str) -> str:
    n = font.split("+")[-1].lower().replace(" ", "").replace("-", "").replace(",", "")
    for suf in ("book", "regular", "roman", "mt", "ps"):
        if n.endswith(suf) and len(n) > len(suf) + 2:
            n = n[: -len(suf)]
    return n


def _pick_font(page, span: TextSpan, text: str):
    """Devuelve (fontname, fontbuffer|None, substituted)."""
    name = span.font.split("+")[-1]
    if name.lower() in _BASE14:
        return _BASE14[name.lower()], None, False
    doc = page.parent
    for xref, ext, _typ, base, *_ in page.get_fonts():
        if _norm(base) != _norm(name) or ext in ("n/a", ""):
            continue
        if "+" in base:  # subconjunto: sin glifos ni cmap fiables para texto nuevo
            break
        try:
            buf = doc.extract_font(xref)[3]
            font = pymupdf.Font(fontbuffer=buf)
        except Exception:
            break
        if buf and all(font.has_glyph(ord(c)) for c in text if not c.isspace()):
            return f"NX{xref}", buf, False
        break
    return _fallback(span.flags), None, True


def _redact_rect(span: TextSpan) -> pymupdf.Rect:
    r = pymupdf.Rect(span.bbox)
    dy = r.height * 0.3  # banda central: no toca líneas vecinas
    return pymupdf.Rect(r.x0 + 0.5, r.y0 + dy, r.x1 - 0.5, r.y1 - dy)


class _EditSpan:
    def __init__(self, span: TextSpan, text: str) -> None:
        self.span, self.text = span, text
        self._backup: pymupdf.Document | None = None
        self.result: EditResult | None = None

    def do(self, doc) -> None:
        i = self.span.page
        if self._backup is None:
            bk = pymupdf.open()
            bk.insert_pdf(doc, from_page=i, to_page=i)
            self._backup = bk
        page = doc[i]
        fontname, buf, subst = _pick_font(page, self.span, self.text)
        page.add_redact_annot(_redact_rect(self.span))
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                              graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                              text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        if self.text:
            if buf is not None:
                page.insert_font(fontname=fontname, fontbuffer=buf)
            dx, dy = self.span.direction
            rot = {(1, 0): 0, (0, -1): 90, (-1, 0): 180, (0, 1): 270}.get(
                (round(dx), round(dy)), 0)
            page.insert_text(self.span.origin, self.text, fontsize=self.span.size,
                             fontname=fontname, color=self.span.color, rotate=rot)
        self.result = EditResult(fontname, subst)

    def undo(self, doc) -> None:
        i = self.span.page
        doc.delete_page(i)
        doc.insert_pdf(self._backup, from_page=0, to_page=0,
                       start_at=i if i < doc.page_count else -1)


def edit_span(svc, span: TextSpan, text: str) -> EditResult:
    if not 0 <= span.page < svc.page_count:
        raise IndexError(span.page)
    current = {s.id: s for s in extract_spans(svc, span.page)}
    if current.get(span.id) != span:
        raise ValueError("El texto cambió desde que se seleccionó; vuelve a leer la página.")
    cmd = _EditSpan(span, text)
    svc._run(cmd)
    return cmd.result


def delete_span(svc, span: TextSpan) -> EditResult:
    return edit_span(svc, span, "")
