"""Punto de entrada: python -m pdfeditor.app [archivo.pdf] [--dark]"""
from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from .ui.main_window import MainWindow
from .ui.themes import apply_theme


def _doc_factory():
    from .core.document import DocumentService  # T-001 (Nexus)
    return DocumentService()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("PDF Editor")
    dark = "--dark" in argv
    apply_theme(app, "dark" if dark else "light")
    win = MainWindow(_doc_factory)
    win.act_theme.setChecked(dark)
    win.show()
    files = [a for a in argv[1:] if not a.startswith("--")]
    if files:
        win.open_file(files[0])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
