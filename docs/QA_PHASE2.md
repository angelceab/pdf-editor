# QA fase 2 (T-107)

## Parte A: fixtures y OCR empaquetado (2026-12-02, Iris)
- Fixtures nuevas (`tests/fixtures/make_fixtures.py`, sintéticas):
  - `text_fullfont.pdf`: TTF incrustada completa (PyMuPDF).
  - `text_subset.pdf`: la misma TTF como subconjunto `AAAAAA+` (reportlab).
  - `scanned_text.pdf`: página solo imagen a 200 ppp con `SCAN_TEXT` conocido.
  - Textos esperados en `conftest.FONT_TEXT` / `conftest.SCAN_TEXT`.
- OCR: PyMuPDF 1.28 trae Tesseract integrado en MuPDF; solo hacen falta los modelos.
  - `build_scripts/fetch_tessdata.py` descarga `eng`/`spa` de tessdata_fast con SHA-256 fijado
    (unos 6,4 MB) a `third_party/tessdata/` (ignorado por git). Solo se usa al compilar.
  - El ejecutable los lleva en `_internal/tessdata/`. `launcher.py` fija `TESSDATA_PREFIX` si no está definida.
    Para T-104, basta con `page.get_textpage_ocr(language="spa", ...)` sin pasar `tessdata`.
  - `PDFEditor --ocr-smoke out.json`: prueba de OCR offline dentro del binario. La ejecuta `smoke_windows.ps1`.
  - Licencias: Apache-2.0 añadida en `licenses/` y en THIRD_PARTY_NOTICES.
- Pruebas: `tests/qa/test_phase2_fixtures.py` 5/5; suite completa 134/134 (Linux).
  Binario Linux congelado: `--ocr-smoke` OK (spa y eng reconocen el texto).
- Pendiente: confirmar en Windows (CI) y la parte B (QA final tras T-106).
