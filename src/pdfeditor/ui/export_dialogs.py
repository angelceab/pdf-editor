"""Diálogos Comprimir PDF y Exportar a imágenes (T-205, parte export).

La lógica está en core/export.py (T-202). Igual que assemble_dialogs: el diálogo valida y
`job()` devuelve (función, mensaje, con_progreso) para ejecutarla con AssembleWorker.
"""
from __future__ import annotations

from functools import partial
from pathlib import Path

from PySide6.QtWidgets import (QButtonGroup, QFileDialog, QComboBox, QFormLayout, QLabel, QLineEdit,
                               QRadioButton, QSpinBox, QVBoxLayout)

from ..core import assemble, export, export_docx
from .assemble_dialogs import _Base, _default_name, format_ranges, snapshot

LEVELS = (("sin_perdida", "Sin pérdida", "Limpia y recomprime; la calidad no cambia."),
          ("media", "Media", "Imágenes a 150 ppp. Buena para pantalla e impresión normal."),
          ("fuerte", "Fuerte", "Imágenes a 96 ppp. El archivo más pequeño; solo para pantalla."))


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024 or unit == "MB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def compress_message(res) -> str:
    if res.after >= res.before:
        return (f"{res.path.name} creado ({human_size(res.after)}); no se pudo reducir más el "
                "tamaño.")
    return (f"{res.path.name} creado: {human_size(res.before)} → {human_size(res.after)} "
            f"({res.saved_pct:.0f} % menos).")


class CompressDialog(_Base):
    title = "Comprimir PDF"

    def __init__(self, doc, doc_path=None, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.level_buttons: dict[str, QRadioButton] = {}
        grp = QButtonGroup(self)
        box = QVBoxLayout()
        for key, label, hint in LEVELS:
            rb = QRadioButton(label, checked=key == "media")
            grp.addButton(rb)
            box.addWidget(rb)
            h = QLabel(hint, enabled=False)
            h.setContentsMargins(24, 0, 0, 4)
            box.addWidget(h)
            self.level_buttons[key] = rb
        self.lay.addWidget(QLabel("Nivel de compresión:"))
        self.lay.addLayout(box)
        form = QFormLayout()
        self.dest = QLineEdit(_default_name(doc_path, "comprimido"), placeholderText="Archivo PDF nuevo")
        form.addRow("Guardar como:", self._dest_row(self.dest, True, "Guardar PDF comprimido"))
        self.lay.addLayout(form)
        self.lay.addWidget(QLabel("Se crea un PDF nuevo; el documento abierto no cambia.",
                                  enabled=False))
        self._finish_layout("Comprimir")

    def level(self) -> str:
        return next(k for k, rb in self.level_buttons.items() if rb.isChecked())

    def validate(self):
        return self._check_dest_file(self.dest.text())

    def job(self):
        dst = self.dest.text()
        return (partial(export.compress, snapshot(self.doc), dst, self.level(),
                        overwrite=self._overwrite(dst)), compress_message, False)


class ExportImagesDialog(_Base):
    title = "Exportar a imágenes"

    def __init__(self, doc, doc_path=None, selected=(), parent=None):
        super().__init__(parent)
        self.doc, self.page_count = doc, doc.page_count
        base = Path(doc_path) if doc_path else None
        form = QFormLayout()
        self.fmt = QComboBox()
        self.fmt.addItem("PNG (sin pérdida)", "png")
        self.fmt.addItem("JPG (más pequeño)", "jpg")
        self.dpi = QSpinBox(minimum=36, maximum=600, value=150, singleStep=50, suffix=" ppp")
        self.ranges = QLineEdit(format_ranges(selected) if len(selected) > 1 else "",
                                placeholderText="Todas (o p. ej. 1-3,5)")
        self.folder = QLineEdit(str(base.parent / f"{base.stem}_imagenes") if base else "",
                                placeholderText="Carpeta de destino")
        self.stem = QLineEdit("pagina")
        self.info = QLabel(objectName="export_info")
        form.addRow("Formato:", self.fmt)
        form.addRow("Resolución:", self.dpi)
        form.addRow(f"Páginas (de {self.page_count}):", self.ranges)
        form.addRow("Carpeta:", self._dest_row(self.folder, False, "Carpeta para las imágenes"))
        form.addRow("Nombre base:", self.stem)
        form.addRow("", self.info)
        self.lay.addLayout(form)
        self._finish_layout("Exportar")
        for sig in (self.fmt.currentIndexChanged, self.ranges.textChanged, self.stem.textChanged):
            sig.connect(self._update_info)
        self._update_info()

    def pages(self) -> list[int]:
        spec = self.ranges.text().strip()
        return assemble.parse_ranges(spec, self.page_count) if spec else list(range(self.page_count))

    def _update_info(self, *a):
        try:
            n = len(self.pages())
            w = len(str(self.page_count))
            stem = self.stem.text().strip() or "pagina"
            self.info.setText(f"{n} imagen(es): {stem}_{1:0{w}d}.{self.fmt.currentData()}, …")
        except ValueError as exc:
            self.info.setText(str(exc))

    def validate(self):
        try:
            self.pages()
        except ValueError as exc:
            return str(exc)
        if not self.folder.text().strip():
            return "Elige la carpeta donde guardar las imágenes."
        if not self.stem.text().strip() or any(c in self.stem.text() for c in '\\/:*?"<>|'):
            return "Escribe un nombre base válido (sin \\ / : * ? \" < > |)."
        return None

    def job(self):
        folder = self.folder.text()
        fn = partial(export.export_images, snapshot(self.doc), folder, self.fmt.currentData(),
                     self.dpi.value(), self.ranges.text().strip() or None,
                     stem=self.stem.text().strip())
        return fn, f"{{n}} imagen(es) exportada(s) a {folder}", True


class ExportWordDialog(_Base):
    """PDF -> .docx (core/export_docx.py, T-203). Avisa que el diseño puede variar."""
    title = "Exportar a Word"

    def __init__(self, doc, doc_path=None, selected=(), parent=None):
        super().__init__(parent)
        self.doc, self.page_count = doc, doc.page_count
        base = Path(doc_path) if doc_path else None
        form = QFormLayout()
        self.ranges = QLineEdit(format_ranges(selected) if len(selected) > 1 else "",
                                placeholderText="Todas (o p. ej. 1-3,5)")
        self.dest = QLineEdit(str(base.with_suffix(".docx")) if base else "",
                              placeholderText="Documento de Word nuevo (.docx)")
        self.info = QLabel(objectName="word_info")
        form.addRow(f"Páginas (de {self.page_count}):", self.ranges)
        form.addRow("", self.info)
        form.addRow("Guardar como:", self._dest_row(self.dest, True, "Guardar como Word"))
        self.lay.addLayout(form)
        notice = QLabel(export_docx.DOCX_NOTICE, wordWrap=True, objectName="word_notice")
        self.lay.addWidget(notice)
        self.lay.addWidget(QLabel("Las páginas escaneadas sin OCR salen como imagen.",
                                  enabled=False))
        self._finish_layout("Exportar")
        self.ranges.textChanged.connect(self._update_info)
        self._update_info()

    def _browse(self, edit, save, caption):
        p, _ = QFileDialog.getSaveFileName(self, caption, edit.text(), "Documento de Word (*.docx)")
        if p:
            if not p.lower().endswith(".docx"):
                p += ".docx"
            self._confirmed = p
            edit.setText(p)

    def _update_info(self, *a):
        spec = self.ranges.text().strip()
        try:
            n = len(assemble.parse_ranges(spec, self.page_count)) if spec else self.page_count
            self.info.setText(f"{n} página(s) a convertir")
        except ValueError as exc:
            self.info.setText(str(exc))

    def validate(self):
        spec = self.ranges.text().strip()
        if spec:
            try:
                assemble.parse_ranges(spec, self.page_count)
            except ValueError as exc:
                return str(exc)
        dst = self.dest.text().strip()
        if dst and not dst.lower().endswith(".docx"):
            self.dest.setText(dst + ".docx")
        return self._check_dest_file(self.dest.text())

    def job(self):
        dst = self.dest.text()
        fn = partial(export_docx.export_docx, snapshot(self.doc), dst,
                     self.ranges.text().strip() or None, overwrite=self._overwrite(dst))
        return fn, f"Documento de Word creado: {Path(dst).name}", True
