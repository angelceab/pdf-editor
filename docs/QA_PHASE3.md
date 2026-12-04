# QA fase 3 (T-206)

## Parte A: pdf2docx y fixtures (2026-12-02, Iris)

### Licencias (todas compatibles con AGPL-3.0)
| Paquete | Versión | Licencia | Uso |
|---|---|---|---|
| pdf2docx | 0.5.13 | MIT (Artifex) | conversión PDF a Word |
| python-docx | 1.2.0 | MIT | escribe el .docx |
| lxml | 6.2.1 | BSD-3-Clause | XML de python-docx |
| opencv-python-headless | 5.1.0.95 | Apache-2.0 | lo importa pdf2docx al cargar (`common/algorithm.py`) |
| numpy | 2.5.5 | BSD-3 y otras permisivas | dependencia de OpenCV |
| fonttools | 4.69.1 | MIT | métricas de fuentes |
| fire, termcolor | 0.7.1, 3.3.0 | Apache-2.0, MIT | solo CLI de pdf2docx |

El wheel de OpenCV para Windows trae `opencv_videoio_ffmpeg510_64.dll` (FFmpeg, LGPL, 41 MB). pdf2docx no usa vídeo: se puede excluir del build.

### Tamaño en el portable de Windows (wheels win_amd64, cp313)
- Sin excluir nada: +200 MB descomprimido, unos +68 MB en el zip (la v0.2.0 pesa 60 MB).
- Excluyendo la DLL de FFmpeg: unos +160 MB descomprimido, unos +53 MB en el zip.
- OpenCV solo es 132 MB descomprimido (`cv2.pyd` 90 MB).
- Alternativa ligera, sin pdf2docx: python-docx + lxml (unos +11 MB) con texto y párrafos de PyMuPDF, pero sin tablas ni posiciones. Decide @Atlas.

### Build de prueba (Linux, PyInstaller onedir, mismo Python 3.13)
- Binario con PyMuPDF solo: 91 MB. Con pdf2docx: 330 MB.
- El binario congelado convierte `word_layout.pdf`: tabla 3x3 exacta, 1 imagen y los párrafos con acentos.
  El título queda unido al primer párrafo.
- Falta el build de Windows: se hace en T-206B al entrar la dependencia en `requirements.txt`.

### Fixtures nuevas (`tests/fixtures/make_fixtures.py`, sintéticas)
- `bookmarks.pdf`: 6 páginas, marcadores en 3 niveles (`TOC`) y un enlace interno de la página 1 a la 5.
- `merge_a/b/c.pdf`: A4 vertical (3 pág.), carta horizontal (2) y A4 rotada 90° (1).
- `photos.pdf`: 3 páginas con imágenes de 2480x3508 (1,3 MB), para comprimir y exportar a imágenes.
- `word_layout.pdf`: título, párrafos con acentos, tabla con bordes (`WORD_TABLE`) e imagen.
- `tests/qa/test_phase3_fixtures.py`: 4/4. Suite completa: 216 passed (Linux).

## Parte B: QA final fase 3 y v0.3.0-preview (Iris)
- Build: `pdfeditor.spec` incluye pdf2docx y python-docx, quita `opencv_videoio_ffmpeg*` (FFmpeg) y ya no excluye numpy.
  `gen_notices.py` agrega los paquetes de Word y copia sus textos en `licenses/THIRD_PARTY_LICENSES.txt`.
  `build_windows.ps1` instala `requirements.txt` y regenera los avisos.
- Nuevo `PDFEditor --docx-smoke out.json` (texto + tabla a Word dentro del binario), ejecutado por `smoke_windows.ps1`.
- `tests/qa/test_qa_phase3.py` (7): unir conserva tamaño, rotación y render de las 6 páginas; extraer conserva
  marcadores y enlaces; dividir cubre cada página una vez; comprimir sin pérdida deja el render idéntico,
  media y fuerte reducen `photos.pdf` y el original no cambia; imágenes PNG/JPG con dimensiones exactas;
  Word con párrafos, tabla exacta e imagen.
- Suite completa Linux: 239 passed, 1 skipped (binario no construido), 5 corridas seguidas sin fallos.
  No se reprodujo el fallo intermitente que vio Pixel.
- Pendiente: probar la impresión con una impresora física en Windows (la hace Angel).
