import hashlib

import pymupdf
import pytest

from pdfeditor.core.document import DocumentService


def _sig(svc):
    """Huella por página: hash del stream de contenido + rotación."""
    d = svc._doc
    return [(hashlib.sha1(p.read_contents()).hexdigest(), p.rotation) for p in d]


@pytest.fixture
def five(tmp_path):
    d = pymupdf.open()
    for i in range(5):
        d.new_page().insert_text((72, 72), f"Pagina {i}")
    p = tmp_path / "five.pdf"
    d.save(p)
    s = DocumentService()
    s.open(str(p))
    yield s
    s.close()


def test_rotate_undo_redo(five):
    base = _sig(five)
    five.rotate_page(1, 90)
    assert five._doc[1].rotation == 90 and five.is_modified
    assert _sig(five)[0] == base[0] and _sig(five)[2:] == base[2:]
    assert five.undo() and _sig(five) == base
    assert five.redo() and five._doc[1].rotation == 90
    with pytest.raises(ValueError):
        five.rotate_page(0, 45)


def test_delete_undo(five):
    base = _sig(five)
    five.delete_pages([1, 3])
    assert five.page_count == 3 and _sig(five) == [base[0], base[2], base[4]]
    assert five.undo() and _sig(five) == base
    assert five.redo() and five.page_count == 3
    with pytest.raises(ValueError):
        five.delete_pages([0, 1, 2])


def test_insert_blank_undo(five):
    base = _sig(five)
    five.insert_blank_page(2, (300, 400))
    assert five.page_count == 6 and five.page_size(2) == (300, 400)
    assert _sig(five)[:2] == base[:2] and _sig(five)[3:] == base[2:]
    five.undo()
    assert _sig(five) == base
    five.insert_blank_page(99)
    assert five.page_count == 6 and five.page_size(5) == (595, 842)


@pytest.mark.parametrize("src,dst", [(0, 4), (4, 0), (1, 3), (3, 1), (2, 2)])
def test_move_undo(five, src, dst):
    base = _sig(five)
    five.move_page(src, dst)
    exp = base[:]
    exp.insert(dst, exp.pop(src))
    assert _sig(five) == exp
    five.undo()
    assert _sig(five) == base


def test_insert_from(five, pdf_normal):
    base = _sig(five)
    n = pymupdf.open(pdf_normal).page_count
    five.insert_pages_from(str(pdf_normal), 1)
    s = _sig(five)
    assert five.page_count == 5 + n and s[0] == base[0] and s[1 + n:] == base[1:]
    five.undo()
    assert _sig(five) == base
    five.redo()
    assert five.page_count == 5 + n


def test_history_chain_and_save(five, tmp_path):
    base = _sig(five)
    five.rotate_page(0, 180)
    five.delete_pages([4])
    five.move_page(0, 3)
    five.insert_blank_page(0)
    while five.undo():
        pass
    assert _sig(five) == base and not five.can_undo and five.can_redo
    out = tmp_path / "o.pdf"
    five.redo(); five.redo()
    five.save_as(str(out))
    assert not five.is_modified
    r = DocumentService(); r.open(str(out))
    assert r.page_count == 4 and r._doc[0].rotation == 180
    r.close()


def test_rotate_pages_single_undo(five):
    base = _sig(five)
    five.rotate_pages([0, 2, 4], 90)
    assert [p.rotation for p in five._doc] == [90, 0, 90, 0, 90]
    assert five.undo() and _sig(five) == base and not five.can_undo
    assert five.redo() and five._doc[4].rotation == 90
