"""Fixtures compartidas. Los PDFs se generan una vez por sesión en un tmp."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import make_fixtures  # noqa: E402

PDF_PASSWORD = make_fixtures.USER_PWD


@pytest.fixture(scope="session")
def pdf_dir(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("pdfs")
    make_fixtures.make_all(out)
    return out


def _pdf(name: str):
    @pytest.fixture
    def _f(pdf_dir: Path) -> Path:
        return pdf_dir / f"{name}.pdf"
    return _f


pdf_normal = _pdf("normal")
pdf_large = _pdf("large_500")
pdf_rotated = _pdf("rotated")
pdf_protected = _pdf("protected")
pdf_damaged_xref = _pdf("damaged_xref")
pdf_damaged_truncated = _pdf("damaged_truncated")
pdf_scanned = _pdf("scanned")
pdf_signed = _pdf("signed")
pdf_text_fullfont = _pdf("text_fullfont")
pdf_text_subset = _pdf("text_subset")
pdf_scanned_text = _pdf("scanned_text")
pdf_bookmarks = _pdf("bookmarks")
pdf_photos = _pdf("photos")
pdf_word_layout = _pdf("word_layout")


@pytest.fixture
def pdf_merge_set(pdf_dir: Path) -> list[Path]:
    return [pdf_dir / f"merge_{k}.pdf" for k in "abc"]


TOC = make_fixtures.TOC
WORD_TITLE = make_fixtures.WORD_TITLE
WORD_PARAS = make_fixtures.WORD_PARAS
WORD_TABLE = make_fixtures.WORD_TABLE
SCAN_TEXT = make_fixtures.SCAN_TEXT
FONT_TEXT = make_fixtures.FONT_TEXT
