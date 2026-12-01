"""Punto de entrada del ejecutable (PyInstaller). Envuelve pdfeditor.app.main.

Se usa este shim porque src/pdfeditor/app.py usa imports relativos y no puede ser
el script de entrada de PyInstaller. No modifica src/.

Modo smoke test (para QA/CI, sin interacción):
    PDFEditor --smoke-test <entrada.pdf> <salida.pdf> <resultado.json>
Arranca la ventana real (plataforma offscreen), abre el PDF, renderiza, rota una
página, guarda como <salida.pdf>, relee la copia y escribe un JSON con el resultado.
Código de salida 0 = OK.
"""
from __future__ import annotations

import json
import multiprocessing
import os
import sys
import traceback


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
    if len(sys.argv) >= 5 and sys.argv[1] == "--smoke-test":
        sys.exit(_smoke(sys.argv[2], sys.argv[3], sys.argv[4]))
    from pdfeditor.app import main
    sys.exit(main())
