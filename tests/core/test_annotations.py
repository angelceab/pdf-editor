import pymupdf
import pytest

from pdfeditor.core.annotations import AnnotationService
from pdfeditor.core.document import DocumentService
from pdfeditor.core.errors import PdfSaveError
from conftest import PDF_PASSWORD


@pytest.fixture
def ctx(pdf_normal):
    s = DocumentService()
    s.open(str(pdf_normal))
    yield s, AnnotationService(s)
    s.close()


def _px(svc, i=0):
    return svc.render_page(i, 1.0).samples


def _all_kinds(a):
    return [
        a.add_text(0, (72, 72, 300, 110), "Hola CoreNet ñ", fontsize=14, color=(0, 0, 1)),
        a.add_shape(0, "rect", (72, 150, 200, 230), color=(1, 0, 0), fill=(0.9, 0.9, 1)),
        a.add_shape(0, "ellipse", (220, 150, 350, 230), color=(0, 0.5, 0)),
        a.add_shape(0, "line", (72, 260, 300, 260), width=2),
        a.add_shape(0, "arrow", (72, 300, 300, 340)),
        a.add_shape(0, "highlight", (72, 400, 300, 420)),
    ]


def test_create_all_and_list(ctx):
    svc, a = ctx
    base_contents = svc._doc[0].read_contents()
    before = _px(svc)
    ids = _all_kinds(a)
    specs = {s.id: s for s in a.list(0)}
    assert set(ids) <= set(specs)
    assert [specs[i].kind for i in ids] == ["text", "rect", "ellipse", "line", "arrow", "highlight"]
    assert specs[ids[0]].text == "Hola CoreNet ñ" and specs[ids[0]].fontsize == 14
    assert specs[ids[3]].rect == (72, 260, 300, 260)
    assert _px(svc) != before and svc.is_modified
    assert svc._doc[0].read_contents() == base_contents  # contenido original intacto


def test_move_delete_undo_redo(ctx):
    svc, a = ctx
    before = _px(svc)
    rid = a.add_shape(0, "rect", (100, 100, 200, 200))
    lid = a.add_shape(0, "arrow", (50, 50, 150, 80))
    a.move(rid, 10, 20)
    assert a.get(rid).rect == (110, 120, 210, 220)
    a.move(lid, 5, 5)
    assert a.get(lid).rect == (55, 55, 155, 85) and a.get(lid).kind == "arrow"
    a.update(rid, color=(0, 0, 1), width=3)
    assert a.get(rid).color == (0, 0, 1) and a.get(rid).width == 3
    a.delete(rid)
    assert a.get(rid) is None
    assert svc.undo() and a.get(rid).color == (0, 0, 1)
    assert svc.undo() and a.get(rid).width == 1.5
    assert svc.undo() and a.get(lid).rect == (50, 50, 150, 80)
    assert svc.undo() and a.get(rid).rect == (100, 100, 200, 200)
    assert svc.redo() and a.get(rid).rect == (110, 120, 210, 220)
    while svc.undo():
        pass
    assert a.list(0) == [] and _px(svc) == before


def test_same_after_save_and_reopen(ctx, tmp_path):
    svc, a = ctx
    _all_kinds(a)
    shown = _px(svc)
    specs = a.list(0)
    out = tmp_path / "anot.pdf"
    svc.save_as(str(out))
    r = DocumentService()
    r.open(str(out))
    ra = AnnotationService(r)
    assert ra.list(0) == specs
    assert _px(r) == shown
    rid = ra.list(0)[1].id
    ra.move(rid, 5, 0)  # sigue siendo editable tras reabrir
    assert ra.get(rid).rect[0] == specs[1].rect[0] + 5
    r.close()


def test_export_flattened(ctx, tmp_path):
    svc, a = ctx
    _all_kinds(a)
    shown = _px(svc)
    out = tmp_path / "flat.pdf"
    a.export_flattened(str(out))
    assert len(a.list(0)) == 6  # el documento en edición no cambia
    f = pymupdf.open(str(out))
    assert list(f[0].annots()) == []
    flat = f[0].get_pixmap(alpha=False).samples
    diff = sum(1 for x, y in zip(flat, shown) if abs(x - y) > 40)
    assert diff < len(shown) * 0.005
    with pytest.raises(PdfSaveError):
        a.export_flattened(str(svc._path))


def test_protected_export_stays_encrypted(pdf_protected, tmp_path):
    s = DocumentService()
    s.open(str(pdf_protected), PDF_PASSWORD)
    a = AnnotationService(s)
    a.add_shape(0, "rect", (10, 10, 50, 50))
    out = tmp_path / "pf.pdf"
    a.export_flattened(str(out))
    d = pymupdf.open(str(out))
    assert d.needs_pass and d.authenticate(PDF_PASSWORD)
    s.close()


def test_validation(ctx):
    svc, a = ctx
    with pytest.raises(ValueError):
        a.add_shape(0, "estrella", (0, 0, 10, 10))
    with pytest.raises(ValueError):
        a.add_text(0, (0, 0, 10, 10), "")
    with pytest.raises(IndexError):
        a.add_shape(99, "rect", (0, 0, 10, 10))
    with pytest.raises(KeyError):
        a.move("no-existe", 1, 1)
