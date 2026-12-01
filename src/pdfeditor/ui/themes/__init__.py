"""Temas claro/oscuro (QSS)."""
from pathlib import Path

from PySide6.QtWidgets import QApplication

THEMES = ("light", "dark")
_DIR = Path(__file__).parent


def apply_theme(app: QApplication, name: str) -> None:
    if name not in THEMES:
        raise ValueError(f"Tema desconocido: {name}")
    app.setStyleSheet((_DIR / f"{name}.qss").read_text(encoding="utf-8"))
    app.setProperty("pdfeditor_theme", name)
