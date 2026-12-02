"""OCR offline (Tesseract integrado en MuPDF) y edición de palabras reconocidas.

- ocr_pages: añade una capa de texto invisible (render_mode=3) sobre la imagen; no rasteriza
  ni toca la imagen original. Un único paso de deshacer.
- replace_ocr_word: cubre la palabra con el color de fondo muestreado e inserta el texto nuevo
  visible con el color de tinta muestreado. Texto vacío = borrar.
Sin red: los modelos se leen de `tessdata` (parámetro, TESSDATA_PREFIX o third_party/tessdata).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from .errors import PdfError

_REPO_TESSDATA = Path(__file__).resolve().parents[3] / "third_party" / "tessdata"


class OcrUnavailable(PdfError):
    """Faltan los modelos de OCR (tessdata)."""


@dataclass(frozen=True)
class OcrWord:
    page: int
    text: str
    bbox: tuple[float, float, float, float]


def find_tessdata(tessdata: str | None = None) -> str:
    for c in (tessdata, os.environ.get("TESSDATA_PREFIX"), str(_REPO_TESSDATA)):
        if c and Path(c, "eng.traineddata").is_file():
            return str(c)
    raise OcrUnavailable("No se encontraron los modelos de OCR (tessdata).")


def page_needs_ocr(svc, index: int) -> bool:
    with svc._lock:
        pg = svc._require()[index]
        return not pg.get_text("text").strip() and bool(pg.get_images())


def _backup(doc, pages):
    bk = pymupdf.open()
    for i in pages:
        bk.insert_pdf(doc, from_page=i, to_page=i)
    return bk


def _restore(doc, bk, pages):
    for k, i in enumerate(pages):
        doc.delete_page(i)
        doc.insert_pdf(bk, from_page=k, to_page=k, start_at=i if i < doc.page_count else -1)


def _fit_size(text: str, width: float, height: float) -> float:
    w1 = pymupdf.get_text_length(text, fontname="helv", fontsize=1) or 1
    return max(1.0, min(height * 0.9, width / w1))


class OcrCancelled(PdfError):
    """El OCR se canceló; el documento quedó como antes."""


class _OcrPages:
    def __init__(self, pages, language, tessdata, dpi):
        self.pages, self.language, self.tessdata, self.dpi = pages, language, tessdata, dpi
        self._bk = None      # páginas originales (undo)
        self._after = None   # páginas con OCR (redo sin repetir OCR)
        self.words = 0

    def ocr_page(self, doc, i) -> int:
        page = doc[i]
        rot = page.rotation
        if rot:  # OCR en espacio sin rotar: la imagen escaneada está derecha ahí
            page.set_rotation(0)
        tp = page.get_textpage_ocr(language=self.language, dpi=self.dpi, full=True,
                                   tessdata=self.tessdata)
        n = 0
        for x0, y0, x1, y1, w, *_ in page.get_text("words", textpage=tp):
            if not w.strip():
                continue
            r = pymupdf.Rect(x0, y0, x1, y1)
            page.insert_text((r.x0, r.y1 - 0.2 * r.height), w,
                             fontsize=_fit_size(w, r.width, r.height),
                             fontname="helv", render_mode=3)
            n += 1
        if rot:
            page.set_rotation(rot)
        return n

    def do(self, doc):
        if self._bk is None:
            self._bk = _backup(doc, self.pages)
        if self._after is not None:
            _restore(doc, self._after, self.pages)
            return
        self.words = sum(self.ocr_page(doc, i) for i in self.pages)
        self._after = _backup(doc, self.pages)

    def undo(self, doc):
        _restore(doc, self._bk, self.pages)


def ocr_pages(svc, pages=None, language: str = "spa+eng", tessdata: str | None = None,
              dpi: int = 300, force: bool = False, progress=None, cancel=None) -> int:
    """OCR de las páginas (por defecto, las que solo tienen imagen) como UN paso de deshacer.

    progress(hechas, total) se llama tras cada página; si cancel() devuelve True se restauran
    las páginas procesadas y se lanza OcrCancelled. El bloqueo del documento se libera entre
    páginas para que la interfaz pueda seguir renderizando.
    """
    td = find_tessdata(tessdata)
    idx = range(svc.page_count) if pages is None else pages
    todo = [i for i in idx if force or page_needs_ocr(svc, i)]
    if not todo:
        return 0
    cmd = _OcrPages(todo, language, td, dpi)
    with svc._lock:
        cmd._bk = _backup(svc._require(), todo)
    done: list[int] = []
    try:
        for n, i in enumerate(todo, 1):
            if cancel and cancel():
                raise OcrCancelled("OCR cancelado.")
            with svc._lock:
                cmd.words += cmd.ocr_page(svc._require(), i)
            done.append(i)
            if progress:
                progress(n, len(todo))
    except BaseException:
        with svc._lock:
            doc = svc._require()
            for i in done:
                k = todo.index(i)
                doc.delete_page(i)
                doc.insert_pdf(cmd._bk, from_page=k, to_page=k,
                               start_at=i if i < doc.page_count else -1)
        raise
    with svc._lock:
        cmd._after = _backup(svc._require(), todo)
        h = svc._history  # registrar sin re-ejecutar do() (equivale a History.execute)
        h._undo.append(cmd)
        h._redo.clear()
        if len(h._undo) > h.limit:
            h._undo.pop(0)
        svc._modified = True
    return cmd.words


def ocr_words(svc, index: int) -> list[OcrWord]:
    with svc._lock:
        pg = svc._require()[index]
        return [OcrWord(index, w[4], tuple(w[:4])) for w in pg.get_text("words")]


def _sample(page, rect: pymupdf.Rect):
    """(fondo, tinta) en RGB 0..1: mediana del anillo exterior y media del 10 % más oscuro."""
    outer = (rect + (-3, -3, 3, 3)) & page.rect
    pix = page.get_pixmap(clip=outer, dpi=150, colorspace=pymupdf.csRGB, alpha=False)
    w, h, s, n = pix.width, pix.height, pix.samples, pix.n
    px = [tuple(s[(y * w + x) * n:(y * w + x) * n + 3]) for y in range(h) for x in range(w)]
    m = max(1, round(3 * 150 / 72) - 1)
    ring = [px[y * w + x] for y in range(h) for x in range(w)
            if x < m or y < m or x >= w - m or y >= h - m] or px
    inner = [px[y * w + x] for y in range(m, h - m) for x in range(m, w - m)] or px

    def med(c):
        v = sorted(p[c] for p in ring)
        return v[len(v) // 2] / 255

    bg = tuple(med(c) for c in range(3))
    dark = sorted(inner, key=sum)[: max(1, len(inner) // 10)]
    ink = tuple(sum(p[c] for p in dark) / len(dark) / 255 for c in range(3))
    return bg, ink


class _ReplaceWord:
    def __init__(self, word: OcrWord, text: str):
        self.word, self.text = word, text
        self._bk = None

    def do(self, doc):
        i = self.word.page
        if self._bk is None:
            self._bk = _backup(doc, [i])
        page = doc[i]
        rot = page.rotation
        if rot:  # bbox de get_text("words") está en espacio sin rotar
            page.set_rotation(0)
        r = pymupdf.Rect(self.word.bbox)
        bg, ink = _sample(page, r)
        page.add_redact_annot(r)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                              graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                              text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        page.draw_rect(r + (-1, -1, 1, 1), color=None, fill=bg, overlay=True)
        if self.text:
            fs = _fit_size(self.text, r.width, r.height)
            page.insert_text((r.x0, r.y1 - 0.2 * r.height), self.text, fontsize=fs,
                             fontname="helv", color=ink)
        if rot:
            page.set_rotation(rot)

    def undo(self, doc):
        _restore(doc, self._bk, [self.word.page])


def replace_ocr_word(svc, word: OcrWord, text: str) -> None:
    if word not in ocr_words(svc, word.page):
        raise ValueError("La palabra cambió desde que se seleccionó; vuelve a leer la página.")
    svc._run(_ReplaceWord(word, text))
