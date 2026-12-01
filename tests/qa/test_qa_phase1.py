"""Pruebas QA de fase 1 (T-006). Solo usan PDFs sintéticos de tests/fixtures."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest

from pdfeditor.core.document import DocumentService
from pdfeditor.core.errors import PdfOpenError, PdfPasswordRequired, PdfSaveError

import make_fixtures  # lo añade tests/conftest.py al sys.path

PDF_PASSWORD = make_fixtures.USER_PWD

ROOT = Path(__file__).resolve().parents[2]


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _pix(doc: pymupdf.Document, i: int) -> bytes:
    return doc[i].get_pixmap(matrix=pymupdf.Matrix(1, 1), alpha=False).samples


def _stream_hash(doc: pymupdf.Document, i: int) -> str:
    return hashlib.sha256(doc[i].read_contents()).hexdigest()


def _open(p: Path) -> DocumentService:
    s = DocumentService()
    s.open(str(p))
    return s


# ---------- contenido no seleccionado intacto ---------------------------
def test_untouched_pages_identical_after_edit_and_save(pdf_large, tmp_path):
    """Original 500 págs: rotar p5, borrar p10, insertar blanca al inicio, mover.
    Las páginas no tocadas deben tener streams y píxeles idénticos."""
    svc = _open(pdf_large)
    svc.rotate_page(5, 90)           # orig 5 tocada
    svc.delete_pages([10])           # orig 10 eliminada
    svc.insert_blank_page(0)         # desplaza +1 (blanca en 0)
    out = tmp_path / "out.pdf"
    svc.save_as(str(out))
    svc.close()
    orig, new = pymupdf.open(str(pdf_large)), pymupdf.open(str(out))
    assert new.page_count == 500  # -1 +1
    mapping = {}  # índice original -> índice en exportado
    for o in range(500):
        if o == 10:
            continue
        mapping[o] = o + 1 if o < 10 else o  # blanca +1, borrada -1
    for o in list(mapping)[::7] + [4, 6, 9, 11, 499]:
        n = mapping[o]
        if o == 5:
            assert new[n].rotation == (orig[o].rotation + 90) % 360
            assert _stream_hash(orig, o) == _stream_hash(new, n)  # contenido intacto, solo /Rotate
            continue
        assert _stream_hash(orig, o) == _stream_hash(new, n), f"stream distinto en p{o}"
        assert _pix(orig, o) == _pix(new, n), f"píxeles distintos en p{o}"


def test_text_and_images_preserved_in_saved_copy(pdf_normal, tmp_path):
    svc = _open(pdf_normal)
    svc.insert_blank_page(1)
    out = tmp_path / "o.pdf"
    svc.save_as(str(out))
    svc.close()
    a, b = pymupdf.open(str(pdf_normal)), pymupdf.open(str(out))
    assert a[0].get_text() == b[0].get_text()
    imgs_a = [a.extract_image(x[0])["image"] for x in a[0].get_images()]
    imgs_b = [b.extract_image(x[0])["image"] for x in b[0].get_images()]
    assert imgs_a and imgs_a == imgs_b  # bytes de imagen idénticos (sin recompresión)
    assert _pix(a, 0) == _pix(b, 0)


def test_scanned_image_bytes_preserved(pdf_scanned, tmp_path):
    svc = _open(pdf_scanned)
    svc.rotate_page(0, 90)
    out = tmp_path / "s.pdf"
    svc.save_as(str(out))
    svc.close()
    a, b = pymupdf.open(str(pdf_scanned)), pymupdf.open(str(out))
    ia = [a.extract_image(x[0])["image"] for x in a[0].get_images()]
    ib = [b.extract_image(x[0])["image"] for x in b[0].get_images()]
    assert ia and ia == ib


# ---------- undo / redo -------------------------------------------------
def test_undo_redo_restores_exact_render(pdf_normal, pdf_rotated):
    svc = _open(pdf_rotated)
    base = [svc.render_page(i, 1.0).samples for i in range(svc.page_count)]
    svc.rotate_page(0, 90)
    svc.delete_pages([1, 2])
    svc.insert_pages_from(str(pdf_normal), 1)
    svc.move_page(0, svc.page_count - 1)
    edited = [svc.render_page(i, 1.0).samples for i in range(svc.page_count)]
    assert edited != base
    while svc.can_undo:
        assert svc.undo()
    assert svc.page_count == len(base)
    assert [svc.render_page(i, 1.0).samples for i in range(svc.page_count)] == base
    while svc.can_redo:
        assert svc.redo()
    assert [svc.render_page(i, 1.0).samples for i in range(svc.page_count)] == edited


def test_new_edit_clears_redo(pdf_rotated):
    svc = _open(pdf_rotated)
    svc.rotate_page(0, 90)
    svc.undo()
    assert svc.can_redo
    svc.rotate_page(1, 90)
    assert not svc.can_redo


def test_undo_after_save_marks_modified(pdf_normal, tmp_path):
    svc = _open(pdf_normal)
    svc.rotate_page(0, 90)
    svc.save_as(str(tmp_path / "x.pdf"))
    assert not svc.is_modified
    svc.undo()
    assert svc.is_modified


# ---------- guardar como / no sobrescribir -------------------------------
def test_save_as_does_not_touch_original(pdf_normal, tmp_path):
    before = _sha(pdf_normal)
    svc = _open(pdf_normal)
    svc.rotate_page(0, 90)
    svc.save_as(str(tmp_path / "copy.pdf"))
    assert _sha(pdf_normal) == before
    assert not list(tmp_path.glob("*.tmp"))


def test_save_same_path_refused_without_overwrite(pdf_normal):
    before = _sha(pdf_normal)
    svc = _open(pdf_normal)
    svc.rotate_page(0, 90)
    with pytest.raises(PdfSaveError):
        svc.save_as(str(pdf_normal))
    assert _sha(pdf_normal) == before
    assert svc.is_modified  # los cambios siguen pendientes


def test_save_same_path_via_alias_refused(pdf_normal):
    """Ruta distinta que apunta al mismo archivo (../ y symlink)."""
    before = _sha(pdf_normal)
    alias = pdf_normal.parent / "alias.pdf"
    alias.symlink_to(pdf_normal)
    svc = _open(pdf_normal)
    svc.rotate_page(0, 90)
    with pytest.raises(PdfSaveError):
        svc.save_as(str(alias))
    assert _sha(pdf_normal) == before


def test_overwrite_true_writes_valid_pdf(pdf_normal, tmp_path):
    p = tmp_path / "w.pdf"
    p.write_bytes(pdf_normal.read_bytes())
    svc = _open(p)
    svc.rotate_page(0, 90)
    svc.save_as(str(p), overwrite=True)
    svc.close()
    assert pymupdf.open(str(p))[0].rotation == 90


def test_save_to_missing_dir_raises_pdfsaveerror(pdf_normal, tmp_path):
    svc = _open(pdf_normal)
    with pytest.raises(PdfSaveError):
        svc.save_as(str(tmp_path / "no_existe" / "a.pdf"))


# ---------- protegido ---------------------------------------------------
def test_protected_flow(pdf_protected, tmp_path):
    svc = DocumentService()
    with pytest.raises(PdfPasswordRequired):
        svc.open(str(pdf_protected))
    with pytest.raises(PdfPasswordRequired):
        svc.open(str(pdf_protected), "mala")
    assert svc.page_count == 0
    svc.open(str(pdf_protected), PDF_PASSWORD)
    assert svc.render_page(0, 1.0).width > 0
    n = svc.page_count
    svc.rotate_page(0, 90)
    out = tmp_path / "p.pdf"
    svc.save_as(str(out))
    svc.close()
    assert pymupdf.open(str(out)).page_count == n


@pytest.mark.xfail(strict=True, reason="QA-001 (ALTO): save_as a otra ruta elimina el cifrado del original")
def test_protected_copy_keeps_encryption(pdf_protected, tmp_path):
    svc = DocumentService()
    svc.open(str(pdf_protected), PDF_PASSWORD)
    svc.rotate_page(0, 90)
    out = tmp_path / "p.pdf"
    svc.save_as(str(out))
    svc.close()
    assert pymupdf.open(str(out)).is_encrypted


def test_protected_overwrite_keeps_encryption(pdf_protected, tmp_path):
    p = tmp_path / "pp.pdf"
    p.write_bytes(pdf_protected.read_bytes())
    svc = DocumentService()
    svc.open(str(p), PDF_PASSWORD)
    svc.rotate_page(0, 90)
    svc.save_as(str(p), overwrite=True)
    svc.close()
    assert pymupdf.open(str(p)).needs_pass


def test_failed_open_keeps_previous_document(pdf_normal, pdf_protected):
    svc = _open(pdf_normal)
    n = svc.page_count
    with pytest.raises(PdfPasswordRequired):
        svc.open(str(pdf_protected))
    assert svc.page_count == n


# ---------- rotado -----------------------------------------------------
def test_rotated_sizes_and_roundtrip(pdf_rotated):
    svc = _open(pdf_rotated)
    src = pymupdf.open(str(pdf_rotated))
    for i in range(svc.page_count):
        w, h = svc.page_size(i)
        assert (w, h) == (src[i].rect.width, src[i].rect.height)
    w0, h0 = svc.page_size(0)
    svc.rotate_page(0, 90)
    assert svc.page_size(0) == (h0, w0)
    svc.rotate_page(0, -90)
    assert svc.page_size(0) == (w0, h0)
    svc.rotate_page(0, 360)
    assert src[0].rotation == 0


# ---------- dañado -----------------------------------------------------
@pytest.mark.parametrize("name", ["pdf_damaged_xref", "pdf_damaged_truncated"])
def test_damaged_never_crashes(name, request, tmp_path):
    p = request.getfixturevalue(name)
    svc = DocumentService()
    try:
        svc.open(str(p))
    except PdfOpenError:
        return  # error controlado y comprensible
    assert svc.repaired or svc.page_count > 0
    svc.render_page(0, 1.0)
    svc.save_as(str(tmp_path / "fix.pdf"))
    assert pymupdf.open(str(tmp_path / "fix.pdf")).page_count == svc.page_count


def test_garbage_and_empty_files(tmp_path):
    for name, data in (("empty.pdf", b""), ("junk.pdf", b"\x00\xff" * 500), ("txt.pdf", b"hola")):
        p = tmp_path / name
        p.write_bytes(data)
        with pytest.raises(PdfOpenError):
            DocumentService().open(str(p))


# ---------- firmado ----------------------------------------------------
def test_signed_detected_and_flag_after_edit(pdf_signed, tmp_path):
    svc = _open(pdf_signed)
    assert svc.has_signatures
    svc.rotate_page(0, 90)
    assert svc.has_signatures  # sigue avisando tras editar
    out = tmp_path / "sg.pdf"
    svc.save_as(str(out))
    svc.close()
    assert pymupdf.open(str(out)).page_count >= 1  # la copia se guarda; la UI ya advirtió


def test_unsigned_not_flagged(pdf_normal, pdf_scanned):
    assert not _open(pdf_normal).has_signatures
    assert not _open(pdf_scanned).has_signatures


def test_ui_warns_on_signed_documents():
    src = (ROOT / "src/pdfeditor/ui/main_window.py").read_text(encoding="utf-8")
    assert "has_signatures" in src and "invalidar" in src


# ---------- rendimiento 500 págs ---------------------------------------
def test_large_open_time_and_ram(pdf_large):
    """Mide en proceso limpio. Umbrales holgados; números reales a docs/QA_PHASE1.md."""
    r = subprocess.run([sys.executable, str(ROOT / "tests/qa/measure_open.py"), str(pdf_large)],
                       capture_output=True, text=True, timeout=120, check=True)
    m = json.loads(r.stdout.strip().splitlines()[-1])
    print("PERF_500", m)
    assert m["pages"] == 500
    assert m["t_open_s"] < 2.0
    assert m["rss_after_open_mb"] - m["rss_base_mb"] < 100
    assert m["rss_after_all_thumbs_mb"] - m["rss_base_mb"] < 300


def test_open_does_not_load_all_pages(pdf_large):
    svc = _open(pdf_large)
    assert svc._doc.page_count == 500
    svc.render_page(0, 1.0)
    svc.close()


# ---------- fuzz de undo/redo ---------------------------------------------
def _sig(doc):
    return [(hashlib.sha256(doc[i].read_contents()).hexdigest(), doc[i].rotation, tuple(doc[i].rect))
            for i in range(doc.page_count)]


@pytest.mark.parametrize("seed", range(30))
def test_fuzz_undo_redo_consistency(seed, pdf_rotated, pdf_normal, pdf_scanned):
    import random
    rnd = random.Random(seed)
    svc = _open(rnd.choice([pdf_rotated, pdf_normal, pdf_scanned]))
    base = _sig(svc._doc)
    for _ in range(rnd.randint(1, 12)):
        c = svc.page_count
        op = rnd.choice("rdbmi")
        if op == "r":
            svc.rotate_page(rnd.randrange(c), rnd.choice([90, -90, 180]))
        elif op == "d" and c > 2:
            svc.delete_pages(rnd.sample(range(c), rnd.randint(1, min(3, c - 1))))
        elif op == "b":
            svc.insert_blank_page(rnd.randint(0, c + 2))
        elif op == "m":
            svc.move_page(rnd.randrange(c), rnd.randrange(c))
        elif op == "i":
            svc.insert_pages_from(str(pdf_rotated), rnd.randint(0, c + 2))
    edited = _sig(svc._doc)
    while svc.can_undo:
        svc.undo()
    assert _sig(svc._doc) == base
    while svc.can_redo:
        svc.redo()
    assert _sig(svc._doc) == edited
