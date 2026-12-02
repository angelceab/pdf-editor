"""Panel derecho contextual de propiedades (T-105)."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QColorDialog, QDoubleSpinBox, QFormLayout, QLabel,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)


def _hex(rgb) -> str:
    return QColor.fromRgbF(*rgb).name() if rgb else "—"


class PropertiesPanel(QWidget):
    annotationChangeRequested = Signal(str, dict)  # id, cambios para AnnotationService.update

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("properties")
        self._ann = None
        self.stack = QStackedWidget()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.addWidget(self.stack)
        lay.addStretch()

        self.empty = QLabel("Sin selección")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.stack.addWidget(self.empty)

        # Texto existente (solo lectura: el motor conserva el estilo original).
        w = QWidget()
        f = QFormLayout(w)
        self.t_text, self.t_font, self.t_size = QLabel(), QLabel(), QLabel()
        self.t_color, self.t_style = QLabel(), QLabel()
        self.t_text.setWordWrap(True)
        for lbl, wid in (("Texto", self.t_text), ("Fuente", self.t_font), ("Tamaño", self.t_size),
                         ("Color", self.t_color), ("Estilo", self.t_style)):
            f.addRow(lbl, wid)
        self.t_hint = QLabel("Doble clic o Intro para editar · Supr para borrar")
        self.t_hint.setWordWrap(True)
        f.addRow(self.t_hint)
        self.text_page = w
        self.stack.addWidget(w)

        # Anotación agregada (editable).
        w = QWidget()
        f = QFormLayout(w)
        self.a_kind = QLabel()
        self.a_color = QPushButton()
        self.a_color.clicked.connect(self._pick_color)
        self.a_width = QDoubleSpinBox(minimum=0.5, maximum=20, singleStep=0.5)
        self.a_width.editingFinished.connect(lambda: self._emit(width=self.a_width.value()))
        self.a_size = QDoubleSpinBox(minimum=4, maximum=144, singleStep=1)
        self.a_size.editingFinished.connect(lambda: self._emit(fontsize=self.a_size.value()))
        f.addRow("Tipo", self.a_kind)
        f.addRow("Color", self.a_color)
        f.addRow("Grosor", self.a_width)
        f.addRow("Tamaño", self.a_size)
        self.ann_page = w
        self.stack.addWidget(w)

    def show_none(self) -> None:
        self._ann = None
        self.stack.setCurrentWidget(self.empty)

    def show_span(self, span) -> None:
        if span is None:
            return self.show_none()
        self._ann = None
        self.t_text.setText(span.text)
        self.t_font.setText(span.font.split("+")[-1])
        self.t_size.setText(f"{span.size:g} pt")
        self.t_color.setText(_hex(span.color))
        self.t_style.setText(", ".join(s for s, on in (("negrita", span.bold),
                                                       ("cursiva", span.italic)) if on) or "normal")
        self.stack.setCurrentWidget(self.text_page)

    def show_annotation(self, spec) -> None:
        if spec is None:
            return self.show_none()
        self._ann = spec
        names = {"text": "Texto", "rect": "Rectángulo", "ellipse": "Elipse", "line": "Línea",
                 "arrow": "Flecha", "highlight": "Resaltado"}
        self.a_kind.setText(names.get(spec.kind, spec.kind))
        self.a_color.setText(_hex(spec.color))
        for wdg, val in ((self.a_width, spec.width), (self.a_size, spec.fontsize)):
            wdg.blockSignals(True)
            wdg.setValue(val)
            wdg.blockSignals(False)
        self.a_size.setEnabled(spec.kind == "text")
        self.a_width.setEnabled(spec.kind != "text")
        self.stack.setCurrentWidget(self.ann_page)

    def _emit(self, **changes) -> None:
        if self._ann is not None:
            self.annotationChangeRequested.emit(self._ann.id, changes)

    def _pick_color(self) -> None:
        if self._ann is None:
            return
        c = QColorDialog.getColor(QColor.fromRgbF(*self._ann.color), self, "Color")
        if c.isValid():
            self._emit(color=(c.redF(), c.greenF(), c.blueF()))
