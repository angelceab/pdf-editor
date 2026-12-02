"""T-204: diálogos Unir / Dividir / Extraer y su ejecución en segundo plano."""
from __future__ import annotations

import pymupdf
import pytest
from PySide6.QtWidgets import QMainWindow, QMessageBox

from pdfeditor.core.document import DocumentService
from pdfeditor.ui.assemble_dialogs import format_ranges
from pdfeditor.ui.main_window import MainWindow
from tests.fixtures.make_fixtures import USER_PWD


class _Win(MainWindow):
    closeEvent = QMainWindow.closeEvent


@pytest.fixture
def win(qtbot):
    w = _Win(DocumentService)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    return w


def _run(win, qtbot, dlg):
    dlg.accept()
    assert dlg.result() == dlg.DialogCode.Accepted, dlg.error.text()
    assert win.run_assemble(*dlg.job())
    qtbot.waitUntil(lambda: not win.ocr_busy(), timeout=30000)
    return win.statusBar().currentMessage()


def _texts(path):
    return [p.get_text().strip() for p in pymupdf.open(path)]


def test_format_ranges():
    assert format_ranges([4, 0, 1, 2, 7]) == "1-3,5,8"
    assert format_ranges([]) == ""


def test_merge_with_open_doc_reorder_and_password(win, qtbot, pdf_normal, pdf_merge_set,
                                                  pdf_protected, tmp_path):
    win.open_file(str(pdf_normal))
    win.page_action("delete", [0])  # cambio sin guardar: debe ir en la unión
    n_open = win.doc.page_count
    dlg = win.merge_dialog(exec_dialog=False)
    assert "cambios sin guardar" in dlg.files.item(0).text()
    a, b = pdf_merge_set[:2]
    assert dlg.add_files([str(a), str(b), str(pdf_protected)],
                         password_cb=lambda name: (USER_PWD, True)) == []
    assert dlg.files.count() == 4
    dlg.files.setCurrentRow(2)  # b arriba de a
    dlg.move_selected(-1)
    dlg.dest.setText(str(tmp_path / "unido.pdf"))
    assert "unido.pdf" in _run(win, qtbot, dlg)
    out = pymupdf.open(tmp_path / "unido.pdf")
    na, nb, np_ = (pymupdf.open(a).page_count, pymupdf.open(b).page_count, 2)
    assert out.page_count == n_open + na + nb + np_
    assert out[n_open].get_text() == pymupdf.open(b)[0].get_text()
    assert win.doc.page_count == n_open and win.doc.can_undo  # el abierto no cambia


def test_merge_validation(win, pdf_merge_set, tmp_path):
    dlg = win.merge_dialog(exec_dialog=False)
    assert dlg.files.count() == 0 and not dlg.buttons.button(dlg.buttons.StandardButton.Ok).isEnabled()
    dlg.add_files([str(p) for p in pdf_merge_set[:2]])
    dlg.dest.setText(str(pdf_merge_set[0]))
    dlg.accept()
    assert dlg.result() != dlg.DialogCode.Accepted and "ya existe" in dlg.error.text()
    assert dlg.add_files([str(tmp_path / "no.pdf")], password_cb=lambda n: ("", False))
    assert "No se pudieron añadir" in dlg.error.text()


def test_extract_from_thumbnail_selection(win, qtbot, pdf_normal, tmp_path):
    win.open_file(str(pdf_normal))
    src = _texts(pdf_normal)
    win.thumbs.clearSelection()
    for r in (0, 2):
        win.thumbs.item(r).setSelected(True)
    dlg = win.extract_dialog(exec_dialog=False)
    assert dlg.ranges.text() == "1,3" and "2 página(s)" in dlg.info.text()
    dlg.dest.setText(str(tmp_path / "ext.pdf"))
    _run(win, qtbot, dlg)
    assert _texts(tmp_path / "ext.pdf") == [src[0], src[2]]
    assert win.doc.page_count == len(src)


def test_extract_invalid_range_keeps_dialog_open(win, pdf_normal, tmp_path):
    win.open_file(str(pdf_normal))
    dlg = win.extract_dialog(pages=[], exec_dialog=False)
    dlg.ranges.setText("2-99")
    dlg.dest.setText(str(tmp_path / "x.pdf"))
    dlg.accept()
    assert dlg.result() != dlg.DialogCode.Accepted and "fuera del documento" in dlg.error.text()
    assert not (tmp_path / "x.pdf").exists()


def test_thumbnail_menu_opens_extract(win, pdf_normal, monkeypatch):
    win.open_file(str(pdf_normal))
    seen = {}
    monkeypatch.setattr(type(win), "extract_dialog",
                        lambda self, pages=None, exec_dialog=True: seen.setdefault("p", pages))
    win.thumbs.setCurrentRow(1)
    acts = {a.data(): a for a in win.thumbs.build_menu().actions() if a.data()}
    acts["extract"].trigger()
    assert seen["p"] == [1]


def test_split_every_and_ranges(win, qtbot, pdf_large, tmp_path):
    win.open_file(str(pdf_large))
    dlg = win.split_dialog(exec_dialog=False)
    dlg.every.setValue(200)
    dlg.folder.setText(str(tmp_path / "a"))
    dlg.stem.setText("lote")
    assert "3 PDF" in dlg.info.text()
    assert "3 archivo" in _run(win, qtbot, dlg)
    assert [pymupdf.open(tmp_path / "a" / f"lote_{i}.pdf").page_count for i in (1, 2, 3)] == [200, 200, 100]

    dlg = win.split_dialog(exec_dialog=False)
    dlg.ranges.setText("1-2; 10")
    dlg.ranges.textEdited.emit("1-2; 10")
    assert dlg.r_ranges.isChecked()
    dlg.folder.setText(str(tmp_path / "b"))
    dlg.stem.setText("p")
    _run(win, qtbot, dlg)
    assert [pymupdf.open(tmp_path / "b" / f"p_{i}.pdf").page_count for i in (1, 2)] == [2, 1]


def test_split_existing_files_reports_error(win, qtbot, pdf_normal, tmp_path, monkeypatch):
    win.open_file(str(pdf_normal))
    (tmp_path / "parte_1.pdf").write_bytes(b"x")
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: warned.append(a[2]))
    dlg = win.split_dialog(exec_dialog=False)
    dlg.folder.setText(str(tmp_path))
    dlg.stem.setText("parte")
    _run(win, qtbot, dlg)
    assert warned and "ya existe" in warned[0]
    assert (tmp_path / "parte_1.pdf").read_bytes() == b"x"


def test_busy_blocks_edits_and_actions(win, qtbot, pdf_large, tmp_path):
    win.open_file(str(pdf_large))
    dlg = win.split_dialog(exec_dialog=False)
    dlg.every.setValue(1)
    dlg.folder.setText(str(tmp_path))
    dlg.accept()
    win.run_assemble(*dlg.job())
    assert win.ocr_busy() and not win.act_delete.isEnabled() and not win.act_merge.isEnabled()
    assert not win.page_action("delete", [0])
    qtbot.waitUntil(lambda: not win.ocr_busy(), timeout=60000)
    assert win.act_merge.isEnabled() and win.doc.page_count == 500
