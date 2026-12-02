"""Diálogos Unir / Dividir / Extraer páginas (T-204). La lógica está en core/assemble.py.

Cada diálogo solo recoge y valida opciones; `job()` devuelve (función, mensaje de éxito)
para que la ventana la ejecute en segundo plano con AssembleWorker.
"""
from __future__ import annotations

from functools import partial
from pathlib import Path

import pymupdf
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QDialog, QDialogButtonBox,
                               QFileDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                               QRadioButton, QSpinBox, QVBoxLayout, QWidget)

from ..core import assemble

PDF_FILTER = "Documentos PDF (*.pdf)"


def format_ranges(pages) -> str:
    """[0, 1, 2, 4] -> '1-3,5' (índices 0-based, salida 1-based)."""
    out, ps = [], sorted(set(pages))
    i = 0
    while i < len(ps):
        j = i
        while j + 1 < len(ps) and ps[j + 1] == ps[j] + 1:
            j += 1
        out.append(f"{ps[i] + 1}" if i == j else f"{ps[i] + 1}-{ps[j] + 1}")
        i = j + 1
    return ",".join(out)


class AssembleWorker(QThread):
    """Ejecuta un trabajo de archivos en segundo plano.

    ok_msg: texto con {n} (n.º de archivos) o función resultado -> texto.
    with_progress: pasa progress= y cancel= a la función (p. ej. core.export.export_images).
    """
    succeeded = Signal(str)
    failed = Signal(str)
    progress = Signal(int, int)
    cancelled = Signal()

    def __init__(self, fn, ok_msg, parent=None, with_progress: bool = False):
        super().__init__(parent)
        self._fn, self._ok, self._with_progress = fn, ok_msg, with_progress
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            if self._with_progress:
                res = self._fn(progress=self.progress.emit, cancel=lambda: self._cancel)
            else:
                res = self._fn()
        except Exception as exc:  # ValueError / PdfSaveError / PdfOpenError con mensaje en español
            if type(exc).__name__ == "ExportCancelled":
                self.cancelled.emit()
            else:
                self.failed.emit(str(exc))
            return
        self.succeeded.emit(self._ok(res) if callable(self._ok)
                            else self._ok.format(n=len(res) if isinstance(res, list) else 1))


class _Snapshot:
    """Copia en memoria del documento abierto (con cambios sin guardar), tomada en el hilo de
    la interfaz bajo su lock, para que el trabajo en segundo plano no comparta el documento
    con los renders. Cumple la interfaz de fuente de core.assemble (_require / _path)."""

    def __init__(self, svc):
        with svc._lock:
            self._doc = pymupdf.open("pdf", svc._require().tobytes())
        self._path = getattr(svc, "_path", None)

    def _require(self):
        return self._doc


def snapshot(src):
    return _Snapshot(src) if hasattr(src, "_require") else src


class _Base(QDialog):
    title = ""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(self.title)
        self.setMinimumWidth(460)
        self.lay = QVBoxLayout(self)
        self.error = QLabel(objectName="dialog_error", wordWrap=True)
        self.error.setStyleSheet("color: #c62828")
        self.error.hide()
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                        | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self._confirmed: str | None = None  # destino cuya sobrescritura aceptó el usuario

    def _finish_layout(self, ok_text: str):
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(ok_text)
        self.lay.addWidget(self.error)
        self.lay.addWidget(self.buttons)

    def _dest_row(self, edit: QLineEdit, save: bool, caption: str) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(edit, 1)
        h.addWidget(QPushButton("Examinar…", clicked=partial(self._browse, edit, save, caption)))
        return w

    def _browse(self, edit: QLineEdit, save: bool, caption: str):
        if save:
            p, _ = QFileDialog.getSaveFileName(self, caption, edit.text(), PDF_FILTER)
            if p and not p.lower().endswith(".pdf"):
                p += ".pdf"
            self._confirmed = p or self._confirmed  # el diálogo del sistema ya preguntó
        else:
            p = QFileDialog.getExistingDirectory(self, caption, edit.text())
        if p:
            edit.setText(p)

    def _overwrite(self, dst: str) -> bool:
        return bool(self._confirmed) and Path(self._confirmed) == Path(dst)

    def _check_dest_file(self, dst: str) -> str | None:
        if not dst.strip():
            return "Elige dónde guardar el archivo nuevo."
        if Path(dst).exists() and not self._overwrite(dst):
            return f"{Path(dst).name} ya existe; elige otro nombre."
        return None

    def validate(self) -> str | None:  # pragma: no cover - lo implementan las subclases
        return None

    def accept(self):
        msg = self.validate()
        self.error.setText(msg or "")
        self.error.setVisible(bool(msg))
        if not msg:
            super().accept()


def _default_name(doc_path, suffix: str) -> str:
    if not doc_path:
        return ""
    p = Path(doc_path)
    return str(p.with_name(f"{p.stem}_{suffix}.pdf"))


class MergeDialog(_Base):
    """Lista ordenable de PDFs (arrastrar o Subir/Bajar). Puede incluir el documento abierto."""
    title = "Unir PDFs"

    def __init__(self, doc=None, doc_path=None, parent=None):
        super().__init__(parent)
        self.lay.addWidget(QLabel("Se unirán en este orden (arrastra para cambiarlo):"))
        self.files = QListWidget(objectName="merge_list")
        self.files.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.files.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.files.itemSelectionChanged.connect(self._sync)
        self.files.model().rowsMoved.connect(self._sync)
        row = QHBoxLayout()
        row.addWidget(self.files, 1)
        col = QVBoxLayout()
        self.b_add = QPushButton("Añadir…", clicked=self._add_dialog)
        self.b_remove = QPushButton("Quitar", clicked=self.remove_selected)
        self.b_up = QPushButton("Subir", clicked=lambda: self.move_selected(-1))
        self.b_down = QPushButton("Bajar", clicked=lambda: self.move_selected(1))
        for b in (self.b_add, self.b_remove, self.b_up, self.b_down):
            col.addWidget(b)
        col.addStretch(1)
        row.addLayout(col)
        self.lay.addLayout(row)
        form = QFormLayout()
        self.dest = QLineEdit(_default_name(doc_path, "unido"), placeholderText="Archivo PDF nuevo")
        form.addRow("Guardar como:", self._dest_row(self.dest, True, "Guardar PDF unido"))
        self.lay.addLayout(form)
        self._finish_layout("Unir")
        if doc is not None:
            name = Path(doc_path).name if doc_path else "sin título"
            label = f"Documento abierto ({name})"
            if getattr(doc, "is_modified", False):
                label += ", con cambios sin guardar"
            self._add_item(label, doc, doc_path)
        self._sync()

    def _add_item(self, label: str, source, path) -> None:
        it = QListWidgetItem(label)
        it.setData(256, source)
        it.setData(257, str(path) if path else "")
        it.setToolTip(str(path) if path else label)
        self.files.addItem(it)

    def _add_dialog(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Añadir PDFs", "", PDF_FILTER)
        self.add_files(paths)

    def add_files(self, paths, password_cb=None) -> list[str]:
        """Añade rutas; pide contraseña si hace falta. Devuelve las que no se pudieron añadir."""
        ask = password_cb or (lambda name: QInputDialog.getText(
            self, "Contraseña", f"{name} está protegido. Contraseña:",
            QLineEdit.EchoMode.Password))
        skipped = []
        for p in paths:
            try:
                d = pymupdf.open(p)
            except Exception:
                skipped.append(p)
                continue
            src = p
            if d.needs_pass:
                pw, ok = ask(Path(p).name)
                if not ok or not d.authenticate(pw):
                    d.close()
                    skipped.append(p)
                    continue
                src = (p, pw)
            n = d.page_count
            d.close()
            self._add_item(f"{Path(p).name} ({n} pág.)", src, p)
        if skipped:
            self.error.setText("No se pudieron añadir: " + ", ".join(Path(s).name for s in skipped))
            self.error.show()
        self._sync()
        return skipped

    def sources(self) -> list:
        return [self.files.item(i).data(256) for i in range(self.files.count())]

    def remove_selected(self):
        for it in self.files.selectedItems():
            self.files.takeItem(self.files.row(it))
        self._sync()

    def move_selected(self, step: int):
        rows = sorted((self.files.row(i) for i in self.files.selectedItems()), reverse=step > 0)
        if not rows or (step < 0 and rows[0] == 0) or (step > 0 and rows[0] == self.files.count() - 1):
            return
        for r in rows:
            it = self.files.takeItem(r)
            self.files.insertItem(r + step, it)
            it.setSelected(True)
        self._sync()

    def _sync(self, *a):
        has_sel = bool(self.files.selectedItems())
        for b in (self.b_remove, self.b_up, self.b_down):
            b.setEnabled(has_sel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self.files.count() >= 2)

    def validate(self):
        if self.files.count() < 2:
            return "Añade al menos dos PDFs para unir."
        err = self._check_dest_file(self.dest.text())
        if err:
            return err
        srcs = [Path(self.files.item(i).data(257)) for i in range(self.files.count())
                if self.files.item(i).data(257)]
        if any(Path(self.dest.text()) == s for s in srcs):
            return "El PDF nuevo no puede ser uno de los archivos que vas a unir."
        return None

    def job(self):
        dst = self.dest.text()
        return (partial(assemble.merge, [snapshot(x) for x in self.sources()], dst,
                        overwrite=self._overwrite(dst)),
                f"PDF unido creado: {Path(dst).name}")


class ExtractDialog(_Base):
    """Copia las páginas indicadas a un PDF nuevo. El rango se rellena con la selección."""
    title = "Extraer páginas"

    def __init__(self, doc, doc_path=None, selected=(), parent=None):
        super().__init__(parent)
        self.doc, self.page_count = doc, doc.page_count
        form = QFormLayout()
        self.ranges = QLineEdit(format_ranges(selected) if selected else "",
                                placeholderText="Ej.: 1-3,5,8-")
        self.ranges.textChanged.connect(self._update_info)
        self.info = QLabel(objectName="extract_info")
        form.addRow(f"Páginas (de {self.page_count}):", self.ranges)
        form.addRow("", self.info)
        self.dest = QLineEdit(_default_name(doc_path, "extracto"), placeholderText="Archivo PDF nuevo")
        form.addRow("Guardar como:", self._dest_row(self.dest, True, "Guardar páginas extraídas"))
        self.lay.addLayout(form)
        self.lay.addWidget(QLabel("El documento abierto no cambia.", enabled=False))
        self._finish_layout("Extraer")
        self._update_info()

    def _update_info(self):
        try:
            n = len(assemble.parse_ranges(self.ranges.text(), self.page_count))
            self.info.setText(f"{n} página(s) en el PDF nuevo")
        except ValueError as exc:
            self.info.setText(str(exc) if self.ranges.text().strip() else "")

    def validate(self):
        try:
            assemble.parse_ranges(self.ranges.text(), self.page_count)
        except ValueError as exc:
            return str(exc)
        return self._check_dest_file(self.dest.text())

    def job(self):
        dst = self.dest.text()
        return (partial(assemble.extract, snapshot(self.doc), self.ranges.text(), dst,
                        overwrite=self._overwrite(dst)),
                f"Páginas extraídas a {Path(dst).name}")


class SplitDialog(_Base):
    """Divide en partes de N páginas o por rangos ('1-3; 4-6; 7-')."""
    title = "Dividir PDF"

    def __init__(self, doc, doc_path=None, parent=None):
        super().__init__(parent)
        self.doc, self.page_count = doc, doc.page_count
        self.r_every = QRadioButton("Cada", checked=True)
        self.every = QSpinBox(minimum=1, maximum=max(1, self.page_count), value=1, suffix=" pág.")
        self.r_ranges = QRadioButton("Por rangos")
        self.ranges = QLineEdit(placeholderText="Ej.: 1-3; 4-6; 7-  (una parte por rango)")
        grp = QButtonGroup(self)
        grp.addButton(self.r_every)
        grp.addButton(self.r_ranges)
        r1 = QHBoxLayout()
        r1.addWidget(self.r_every)
        r1.addWidget(self.every)
        r1.addStretch(1)
        r2 = QHBoxLayout()
        r2.addWidget(self.r_ranges)
        r2.addWidget(self.ranges, 1)
        self.lay.addWidget(QLabel(f"El documento tiene {self.page_count} página(s)."))
        self.lay.addLayout(r1)
        self.lay.addLayout(r2)
        self.info = QLabel(objectName="split_info")
        self.lay.addWidget(self.info)
        form = QFormLayout()
        base = Path(doc_path) if doc_path else None
        self.folder = QLineEdit(str(base.parent) if base else "", placeholderText="Carpeta de destino")
        self.stem = QLineEdit(f"{base.stem}_parte" if base else "parte")
        form.addRow("Carpeta:", self._dest_row(self.folder, False, "Carpeta para las partes"))
        form.addRow("Nombre base:", self.stem)
        self.lay.addLayout(form)
        self._finish_layout("Dividir")
        for sig in (self.r_every.toggled, self.every.valueChanged, self.ranges.textChanged,
                    self.stem.textChanged):
            sig.connect(self._update_info)
        self.ranges.textEdited.connect(lambda _: self.r_ranges.setChecked(True))
        self._update_info()

    def specs(self) -> list[str]:
        return [s.strip() for s in self.ranges.text().split(";") if s.strip()]

    def groups(self) -> list[list[int]]:
        if self.r_every.isChecked():
            n = self.every.value()
            return [list(range(a, min(a + n, self.page_count))) for a in range(0, self.page_count, n)]
        specs = self.specs()
        if not specs:
            raise ValueError("Indica al menos un rango, separando las partes con «;».")
        return [assemble.parse_ranges(s, self.page_count) for s in specs]

    def _update_info(self, *a):
        try:
            g = self.groups()
            stem = self.stem.text().strip() or "parte"
            w = len(str(len(g)))
            self.info.setText(f"Se crearán {len(g)} PDF: {stem}_{1:0{w}d}.pdf … {stem}_{len(g):0{w}d}.pdf"
                              if len(g) > 1 else f"Se creará 1 PDF: {stem}_1.pdf")
        except ValueError as exc:
            self.info.setText(str(exc))

    def validate(self):
        try:
            self.groups()
        except ValueError as exc:
            return str(exc)
        if not self.folder.text().strip():
            return "Elige la carpeta donde guardar las partes."
        if not self.stem.text().strip() or any(c in self.stem.text() for c in '\\/:*?"<>|'):
            return "Escribe un nombre base válido (sin \\ / : * ? \" < > |)."
        return None

    def job(self):
        folder, stem = self.folder.text(), self.stem.text().strip()
        if self.r_every.isChecked():
            fn = partial(assemble.split_every, snapshot(self.doc), self.every.value(), folder, stem)
        else:
            fn = partial(assemble.split_ranges, snapshot(self.doc), self.specs(), folder, stem)
        return fn, f"PDF dividido en {{n}} archivo(s) en {folder}"
