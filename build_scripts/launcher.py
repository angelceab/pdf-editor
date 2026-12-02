"""Punto de entrada del ejecutable (PyInstaller). Envuelve pdfeditor.app.main.

Se usa este shim porque src/pdfeditor/app.py usa imports relativos y no puede ser
el script de entrada de PyInstaller. No modifica src/.

Modo smoke test (para QA/CI, sin interacción):
    PDFEditor --smoke-test <entrada.pdf> <salida.pdf> <resultado.json>
Arranca la ventana real (plataforma offscreen), abre el PDF, renderiza, rota una
página, guarda como <salida.pdf>, relee la copia y escribe un JSON con el resultado.
Código de salida 0 = OK.

Modo Word (para QA/CI): PDFEditor --docx-smoke <resultado.json> (exporta texto y tabla con pdf2docx).
Modo OCR (para QA/CI):  PDFEditor --ocr-smoke <resultado.json>
Genera en memoria una página solo-imagen con texto conocido, la reconoce con el
Tesseract integrado de MuPDF y los modelos empaquetados en tessdata/ (sin red).

Al arrancar fija TESSDATA_PREFIX a la carpeta tessdata/ incluida, si existe y no
está definida, para que el OCR funcione offline en el portable.
"""
from __future__ import annotations

import json
import multiprocessing
import os
import sys
import traceback


def _bundled_tessdata() -> str | None:
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    d = os.path.join(base, "tessdata")
    return d if os.path.isdir(d) else None


def _set_tessdata() -> None:
    d = _bundled_tessdata()
    if d and not os.environ.get("TESSDATA_PREFIX"):
        os.environ["TESSDATA_PREFIX"] = d


OCR_SMOKE_TEXT = "Factura numero 2026 total 150"


def _ocr_smoke(result_path: str) -> int:
    res: dict = {"ok": False, "frozen": bool(getattr(sys, "frozen", False)),
                 "tessdata": os.environ.get("TESSDATA_PREFIX")}
    try:
        import pymupdf
        src = pymupdf.open()
        pg = src.new_page()
        pg.insert_text((72, 120), OCR_SMOKE_TEXT, fontsize=22)
        pix = pg.get_pixmap(dpi=200)
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_image(page.rect, pixmap=pix)
        res["text_layer_before"] = page.get_text().strip()
        for lang in ("spa", "eng"):
            tp = page.get_textpage_ocr(language=lang, dpi=200, full=True)
            txt = " ".join(page.get_text(textpage=tp).split())
            res[f"ocr_{lang}"] = txt
            if "Factura" not in txt or "2026" not in txt:
                raise RuntimeError(f"OCR {lang} no reconoció el texto: {txt!r}")
        if res["text_layer_before"]:
            raise RuntimeError("la página de prueba no era solo imagen")
        res["ok"] = True
    except BaseException as exc:  # noqa: BLE001
        res["error"] = f"{type(exc).__name__}: {exc}"
        res["traceback"] = traceback.format_exc()
    with open(result_path, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, ensure_ascii=False)
    return 0 if res["ok"] else 1


DOCX_ROWS = [["Producto", "Cantidad"], ["Router", "2"], ["Switch", "1"]]


def _docx_smoke(result_path: str) -> int:
    """Exporta a Word un PDF generado en memoria (texto + tabla con bordes) y relee el .docx."""
    import tempfile
    res: dict = {"ok": False, "frozen": bool(getattr(sys, "frozen", False))}
    try:
        import pymupdf
        from docx import Document
        from pdfeditor.core.export_docx import export_docx
        tmp = tempfile.mkdtemp(prefix="docx_smoke_")
        src = os.path.join(tmp, "in.pdf")
        doc = pymupdf.open()
        pg = doc.new_page()
        pg.insert_text((72, 80), "Informe numero 2026", fontsize=16)
        x0, y0, cw, rh = 72, 120, 150, 24
        for r, row in enumerate(DOCX_ROWS):
            for c, val in enumerate(row):
                rect = pymupdf.Rect(x0 + c * cw, y0 + r * rh, x0 + (c + 1) * cw, y0 + (r + 1) * rh)
                pg.draw_rect(rect, color=(0, 0, 0), width=1)
                pg.insert_text((rect.x0 + 6, rect.y1 - 7), val, fontsize=11)
        doc.save(src)
        doc.close()
        out = os.path.join(tmp, "out.docx")
        export_docx(src, out)
        d = Document(out)
        res["paragraphs"] = [p.text for p in d.paragraphs if p.text.strip()]
        res["tables"] = [[[c.text.strip() for c in row.cells] for row in t.rows] for t in d.tables]
        if not any("2026" in p for p in res["paragraphs"]):
            raise RuntimeError("falta el texto en el .docx")
        if DOCX_ROWS not in res["tables"]:
            raise RuntimeError("la tabla no llegó igual al .docx")
        res["ok"] = True
    except BaseException as exc:  # noqa: BLE001
        res["error"] = f"{type(exc).__name__}: {exc}"
        res["traceback"] = traceback.format_exc()
    with open(result_path, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, ensure_ascii=False)
    return 0 if res["ok"] else 1


def _smoke(src: str, dst: str, result_path: str) -> int:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    res: dict = {"ok": False, "frozen": bool(getattr(sys, "frozen", False)),
                 "python": sys.version.split()[0], "platform": sys.platform}
    try:
        import pymupdf
        from PySide6 import __version__ as pyside_version
        from PySide6.QtCore import QCoreApplication
        from PySide6.QtWidgets import QApplication

        from pdfeditor.app import _doc_factory
        from pdfeditor.ui.main_window import MainWindow
        from pdfeditor.ui.themes import apply_theme

        res["pymupdf"] = pymupdf.VersionBind
        res["pyside6"] = pyside_version
        app = QApplication.instance() or QApplication(sys.argv[:1])
        apply_theme(app, "light")  # carga el .qss empaquetado
        apply_theme(app, "dark")
        win = MainWindow(_doc_factory)
        win.show()
        if not win.open_file(src):
            raise RuntimeError("open_file devolvió False")
        res["pages"] = win.doc.page_count
        for _ in range(30):  # deja correr el render en hilos
            QCoreApplication.processEvents()
            import time
            time.sleep(0.02)
        img = win.grab().toImage()
        colors = {img.pixel(x, y) for x in range(0, img.width(), 17) for y in range(0, img.height(), 17)}
        res["window_distinct_colors"] = len(colors)
        if len(colors) < 3:
            raise RuntimeError("la ventana renderizó vacía")
        r = win.doc.render_page(0, 1.0)
        res["render"] = [r.width, r.height]
        win.doc.rotate_page(0, 90)
        if not win.save_to(dst):
            raise RuntimeError("save_to devolvió False")
        out = pymupdf.open(dst)
        res["saved_pages"] = out.page_count
        res["saved_rotation_p0"] = out[0].rotation
        if out.page_count != res["pages"] or out[0].rotation != 90:
            raise RuntimeError("la copia guardada no coincide")
        res["ok"] = True
    except BaseException as exc:  # noqa: BLE001
        res["error"] = f"{type(exc).__name__}: {exc}"
        res["traceback"] = traceback.format_exc()
    with open(result_path, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, ensure_ascii=False)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    multiprocessing.freeze_support()
    _set_tessdata()
    if len(sys.argv) >= 3 and sys.argv[1] == "--ocr-smoke":
        sys.exit(_ocr_smoke(sys.argv[2]))
    if len(sys.argv) >= 3 and sys.argv[1] == "--docx-smoke":
        sys.exit(_docx_smoke(sys.argv[2]))
    if len(sys.argv) >= 5 and sys.argv[1] == "--smoke-test":
        sys.exit(_smoke(sys.argv[2], sys.argv[3], sys.argv[4]))
    from pdfeditor.app import main
    sys.exit(main())
