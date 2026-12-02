"""T-107 parte A: fixtures de fase 2 y OCR offline con los modelos empaquetados."""
from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from conftest import FONT_TEXT, SCAN_TEXT

TESSDATA = Path(__file__).resolve().parents[2] / "third_party" / "tessdata"
needs_tessdata = pytest.mark.skipif(
    not (TESSDATA / "spa.traineddata").exists(),
    reason="ejecuta build_scripts/fetch_tessdata.py")


def _fonts(pdf):
    with pymupdf.open(pdf) as d:
        return [(f[3], f[1]) for f in d[0].get_fonts()], d[0].get_text()


def test_fullfont_embedded_complete(pdf_text_fullfont):
    fonts, text = _fonts(pdf_text_fullfont)
    ttf = [n for n, ext in fonts if ext == "ttf"]
    assert ttf and all("+" not in n for n in ttf), fonts  # sin prefijo de subconjunto
    for line in FONT_TEXT:
        assert line in text


def test_subset_font_has_prefix(pdf_text_subset):
    fonts, text = _fonts(pdf_text_subset)
    assert any(ext == "ttf" and "+" in n and len(n.split("+")[0]) == 6 for n, ext in fonts), fonts
    for line in FONT_TEXT:
        assert line in text


def test_scanned_text_has_no_text_layer(pdf_scanned_text):
    with pymupdf.open(pdf_scanned_text) as d:
        assert d[0].get_text().strip() == ""
        assert d[0].get_images()


@needs_tessdata
@pytest.mark.parametrize("lang", ["spa", "eng"])
def test_ocr_offline_recognizes_known_text(pdf_scanned_text, lang):
    with pymupdf.open(pdf_scanned_text) as d:
        page = d[0]
        tp = page.get_textpage_ocr(language=lang, dpi=200, full=True, tessdata=str(TESSDATA))
        got = " ".join(page.get_text(textpage=tp).split())
    for word in ("Factura", "2026", "150", "OCR"):
        assert word in got, got
    if lang == "spa":
        assert "número" in got, got
