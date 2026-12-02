"""Texto agregado y formas como anotaciones editables (T-103).

Interfaz para la UI (coordenadas en puntos PDF, origen arriba-izquierda):

    ann = AnnotationService(document_service)
    ann.add_text(page, rect, text, fontsize=12, color=(0,0,0)) -> id
    ann.add_shape(page, kind, rect, color=(1,0,0), fill=None, width=1.5) -> id
        kind: "rect" | "ellipse" | "line" | "arrow" | "highlight"
        line/arrow: rect = (x0, y0, x1, y1) son los extremos inicio -> fin
    ann.move(id, dx, dy); ann.update(id, **campos_de_AnnSpec); ann.delete(id)
    ann.list(page) -> list[AnnSpec]; ann.get(id) -> AnnSpec | None
    ann.export_flattened(path)  # copia con las anotaciones fijadas al contenido

Cada mutación es un paso de undo/redo del DocumentService.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field, replace

import pymupdf

from .errors import PdfSaveError

KINDS = ("text", "rect", "ellipse", "line", "arrow", "highlight")
_TYPE_TO_KIND = {
    pymupdf.PDF_ANNOT_FREE_TEXT: "text",
    pymupdf.PDF_ANNOT_SQUARE: "rect",
    pymupdf.PDF_ANNOT_CIRCLE: "ellipse",
    pymupdf.PDF_ANNOT_LINE: "line",
    pymupdf.PDF_ANNOT_HIGHLIGHT: "highlight",
}


@dataclass(frozen=True)
class AnnSpec:
    id: str
    page: int
    kind: str
    rect: tuple[float, float, float, float]
    color: tuple[float, float, float] = (0.0, 0.0, 0.0)
    fill: tuple[float, float, float] | None = None
    width: float = 1.5
    text: str = ""
    fontsize: float = 12.0
    extra: dict = field(default_factory=dict, compare=False)


# ---- PDF <-> AnnSpec ---------------------------------------------------
def _find(page, spec_id: str):
    for a in page.annots():
        if a.info.get("id") == spec_id:
            return a
    return None


def _create(doc, s: AnnSpec) -> None:
    page = doc[s.page]
    x0, y0, x1, y1 = s.rect
    if s.kind == "text":
        a = page.add_freetext_annot(pymupdf.Rect(s.rect), s.text, fontsize=s.fontsize,
                                    fontname="helv", text_color=s.color,
                                    fill_color=s.fill, border_width=0)
    elif s.kind == "rect":
        a = page.add_rect_annot(pymupdf.Rect(s.rect))
    elif s.kind == "ellipse":
        a = page.add_circle_annot(pymupdf.Rect(s.rect))
    elif s.kind in ("line", "arrow"):
        a = page.add_line_annot(pymupdf.Point(x0, y0), pymupdf.Point(x1, y1))
        if s.kind == "arrow":
            a.set_line_ends(pymupdf.PDF_ANNOT_LE_NONE, pymupdf.PDF_ANNOT_LE_OPEN_ARROW)
    elif s.kind == "highlight":
        a = page.add_highlight_annot(pymupdf.Rect(s.rect))
    else:
        raise ValueError(f"Tipo no soportado: {s.kind}")
    if s.kind != "text":
        a.set_colors(stroke=s.color, fill=s.fill if s.kind in ("rect", "ellipse") else None)
        if s.kind != "highlight":
            a.set_border(width=s.width)
    a.set_info(subject=f"pdfeditor:{s.kind}")
    a.update()
    doc.xref_set_key(a.xref, "NM", pymupdf.get_pdf_str(s.id))
    # rect lógico (sin el margen que PyMuPDF añade por el borde)
    doc.xref_set_key(a.xref, "NXRect", "[%s]" % " ".join(f"{v:g}" for v in s.rect))


def _remove(doc, s: AnnSpec) -> None:
    page = doc[s.page]  # mantener la página viva mientras se usa la anotación
    a = _find(page, s.id)
    if a is not None:
        page.delete_annot(a)


def _read(page_no: int, a) -> AnnSpec | None:
    kind = _TYPE_TO_KIND.get(a.type[0])
    if kind is None:
        return None
    if a.info.get("subject", "").startswith("pdfeditor:"):
        kind = a.info["subject"].split(":", 1)[1]
    col = a.colors or {}
    stroke = tuple(col.get("stroke") or (0, 0, 0))
    fill = tuple(col["fill"]) if col.get("fill") else None
    width = (a.border or {}).get("width", 1.5) or 1.5
    text, fs = "", 12.0
    doc = a.parent.parent
    t, val = doc.xref_get_key(a.xref, "NXRect")
    if t == "array":
        rect = tuple(float(x) for x in val.strip("[]").split())
    elif kind in ("line", "arrow"):
        v = a.vertices
        rect = (v[0][0], v[0][1], v[1][0], v[1][1])
    else:
        rect = tuple(a.rect)
    if kind == "text":
        text = a.info.get("content", "")
        da = a.parent.parent.xref_get_key(a.xref, "DA")[1]
        m = re.search(r"([\d.]+)\s+Tf", da)
        fs = float(m.group(1)) if m else 12.0
        m = re.search(r"([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+rg", da)
        stroke = tuple(float(x) for x in m.groups()) if m else (0, 0, 0)
    return AnnSpec(a.info.get("id", ""), page_no, kind, tuple(round(x, 2) for x in rect),
                   tuple(round(x, 3) for x in stroke),
                   tuple(round(x, 3) for x in fill) if fill else None,
                   float(width), text, fs)


# ---- comandos reversibles ----------------------------------------------
class _Add:
    def __init__(self, spec): self.spec = spec
    def do(self, doc): _create(doc, self.spec)
    def undo(self, doc): _remove(doc, self.spec)


class _Delete(_Add):
    do, undo = _Add.undo, _Add.do


class _Replace:
    def __init__(self, old, new): self.old, self.new = old, new
    def do(self, doc): _remove(doc, self.old); _create(doc, self.new)
    def undo(self, doc): _remove(doc, self.new); _create(doc, self.old)


# ---- servicio ------------------------------------------------------------
class AnnotationService:
    def __init__(self, svc) -> None:
        self.svc = svc

    def _doc(self):
        return self.svc._require()

    def _check_page(self, page: int) -> None:
        if not 0 <= page < self.svc.page_count:
            raise IndexError(page)

    def _new_id(self) -> str:
        return "nx-" + uuid.uuid4().hex[:12]

    def add_text(self, page: int, rect, text: str, fontsize: float = 12.0,
                 color=(0.0, 0.0, 0.0), fill=None) -> str:
        self._check_page(page)
        if not text:
            raise ValueError("El texto no puede estar vacío.")
        s = AnnSpec(self._new_id(), page, "text", tuple(map(float, rect)), tuple(color),
                    tuple(fill) if fill else None, 0.0, text, float(fontsize))
        self.svc._run(_Add(s))
        return s.id

    def add_shape(self, page: int, kind: str, rect, color=(1.0, 0.0, 0.0),
                  fill=None, width: float = 1.5) -> str:
        self._check_page(page)
        if kind not in KINDS or kind == "text":
            raise ValueError(f"Forma no soportada: {kind}")
        if kind == "highlight" and color == (1.0, 0.0, 0.0):
            color = (1.0, 1.0, 0.0)
        s = AnnSpec(self._new_id(), page, kind, tuple(map(float, rect)), tuple(color),
                    tuple(fill) if fill else None, float(width))
        self.svc._run(_Add(s))
        return s.id

    def list(self, page: int) -> list[AnnSpec]:
        self._check_page(page)
        out = []
        pg = self._doc()[page]
        for a in pg.annots():
            s = _read(page, a)
            if s is not None:
                out.append(s)
        return out

    def get(self, ann_id: str) -> AnnSpec | None:
        for p in range(self.svc.page_count):
            for s in self.list(p):
                if s.id == ann_id:
                    return s
        return None

    def _need(self, ann_id: str) -> AnnSpec:
        s = self.get(ann_id)
        if s is None:
            raise KeyError(ann_id)
        return s

    def move(self, ann_id: str, dx: float, dy: float) -> None:
        s = self._need(ann_id)
        x0, y0, x1, y1 = s.rect
        self.svc._run(_Replace(s, replace(s, rect=(x0 + dx, y0 + dy, x1 + dx, y1 + dy))))

    def update(self, ann_id: str, **changes) -> None:
        s = self._need(ann_id)
        changes.pop("id", None)
        changes.pop("page", None)
        self.svc._run(_Replace(s, replace(s, **changes)))

    def delete(self, ann_id: str) -> None:
        self.svc._run(_Delete(self._need(ann_id)))

    def export_flattened(self, path: str) -> None:
        """Guarda una copia con las anotaciones integradas en el contenido.

        El documento en edición no cambia; las reglas de save_as (no sobrescribir
        el original, recifrar protegidos) se respetan.
        """
        from pathlib import Path
        import os
        svc, doc = self.svc, self._doc()
        dst = Path(path)
        if svc._path is not None and dst.exists() and os.path.samefile(dst, svc._path):
            raise PdfSaveError("No se sobrescribe el original al exportar.")
        try:
            copy = pymupdf.open("pdf", doc.tobytes(garbage=0))
            copy.bake(annots=True, widgets=False)
            tmp = dst.with_suffix(dst.suffix + ".tmp")
            copy.save(str(tmp), garbage=0, **svc._encrypt_opts())
            copy.close()
            os.replace(tmp, dst)
        except Exception as exc:
            raise PdfSaveError(f"No se pudo exportar: {exc}") from exc
