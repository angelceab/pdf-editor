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

## Parte B: QA final fase 2 (2026-12-02, Iris)
`tests/qa/test_qa_phase2.py` (17 pruebas, PDFs sintéticos):
- Editar texto en fuente completa, subconjunto y normal: 0 píxeles cambiados fuera del span (zoom 2);
  tras guardar y reabrir, el texto nuevo y el resto siguen; imágenes idénticas (SHA-256).
- Borrar texto en páginas con rotación 0/90/180/270: cambio solo dentro del span; deshacer restaura.
- PDF protegido: editar + forma, guardar, sigue cifrado y con los cambios.
- PDF firmado: tras editar se conserva el campo de firma.
- Formas + `export_flattened`: original intacto byte a byte, sin anotaciones en la copia, resto intacto.
- OCR + sustituir palabra + guardar y reabrir: buscable; la imagen original se conserva.
- Deshacer/rehacer aleatorio (5 semillas, editar/borrar/forma/rotar): vuelve al estado exacto.

Resultado Linux: suite completa 171 passed, 1 xfailed.

### Errores
- **QA-006 MEDIO** · `core/ocr.py`, `_fit_size` / `replace_ocr_word`.
  Reproducir: OCR de `scanned_text.pdf`, cambiar "150" por "200".
  Esperado: el texto nuevo cabe en el bbox OCR. Real: sobresale ~4 px a la derecha
  (`_fit_size` mide con Helvetica pero el ancho real dibujado es mayor). Puede pisar la palabra siguiente
  si están juntas. Prueba `test_ocr_replace_stays_inside_word_bbox` en xfail estricto: pasará a verde al corregirlo.
- MEDIO (reportado por Pixel): al reabrir un PDF con OCR guardado, la UI no distingue qué texto vino de OCR.
- BAJO: OCR multipágina deja un paso de deshacer por página.
- QA-004 y QA-005 (BAJO): siguen de fase 1.

## T-110: cierre de fase 2 (2026-12-02, Iris)
- QA-006 revalidado: corregido (5b80002/7beb823); la prueba ya no es xfail.
- Linux: 176 passed. Windows CI run 46950928904 (commit ac14754): 175 passed, 1 skipped;
  SMOKE OK y OCR OK en build, runner limpio y contenedor servercore limpio.
- Release v0.2.0-preview: https://github.com/angelceab/pdf-editor/releases/tag/v0.2.0-preview
  `PDFEditor-portable-win64-v0.2.0.zip` (60 MB, incluye tessdata eng/spa),
  SHA-256 13d7796b5cbaf6bd0b5b1fb5b3ecfd34f179677c512033f4b40124d1f15a96a1.
- Pendientes BAJO de fase 1: QA-004 y QA-005.
