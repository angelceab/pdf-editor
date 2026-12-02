# QA Fase 1 — informe (T-006, Iris)

Fecha: 01/12/2026 (America/Lima). Entorno: Linux x86_64, Python 3.13, PyMuPDF 1.28.2, PySide6 6.12.1, Qt offscreen.
Solo PDFs sintéticos (`tests/fixtures/make_fixtures.py`). Ningún servicio externo.

## 1. Pruebas ejecutadas (resultado real)
`QT_QPA_PLATFORM=offscreen .venv/bin/pytest -q` → **100 passed, 1 xfailed** (el xfail es el error QA-001, estricto).
Antes de T-006: 46 passed. Nuevas (tests/qa/): 55.

| Criterio | Prueba | Resultado |
|---|---|---|
| Contenido no seleccionado intacto | `test_untouched_pages_identical_after_edit_and_save` (500 págs: rotar, borrar, insertar; streams SHA-256 + render pixel a pixel original vs exportado en ~77 páginas no tocadas, una de cada 7 más los bordes) | OK |
| Texto/imágenes conservados | `test_text_and_images_preserved_in_saved_copy`, `test_scanned_image_bytes_preserved` (bytes de imagen idénticos, sin recompresión) | OK |
| Undo/redo | `test_undo_redo_restores_exact_render`, `test_new_edit_clears_redo`, `test_undo_after_save_marks_modified` + fuzz 30 semillas (secuencias aleatorias de rotar/borrar/insertar/mover; además 200 semillas ad hoc sin fallos) | OK |
| Guardar como no sobrescribe | original con SHA idéntico; misma ruta, alias por symlink y dir inexistente → `PdfSaveError`; `overwrite=True` válido | OK |
| Protegido | sin clave / clave errónea → `PdfPasswordRequired`; clave correcta abre, edita, guarda; falla de apertura conserva el documento previo | OK, **salvo QA-001** |
| Rotado | tamaños con /Rotate, rotar ±90/360 | OK |
| Dañado | xref dañada y truncado: error controlado o reparación; vacío/basura/texto → `PdfOpenError` | OK |
| Firmado | `has_signatures` True antes y después de editar; no firmado → False; la UI contiene la advertencia (comprobación **estática** del código, no interactiva) | OK |
| Ejecutable congelado | `test_frozen_binary_opens_and_saves` con PATH sin Python | OK (Linux) |

### Rendimiento, PDF de 500 páginas (medido en proceso limpio, `tests/qa/measure_open.py`, RSS de /proc, 3 ejecuciones)
| PDF | Apertura | RSS base → tras abrir | tras render de 3 págs a 100 % | tras miniaturas (zoom 0,2) de las 500 | Tiempo miniaturas 500 |
|---|---|---|---|---|---|
| `large_500.pdf` (fixture, 276 KB, solo texto) | 0,9–1,2 ms | 47,7 → 50,5 MB | 55,8 MB | 55,9 MB | 0,12 s |
| 500 págs con imagen JPEG 800×800 cada una (178 MB, generado ad hoc en /tmp, no versionado) | 1,0 ms | 48,0 → 50,8 MB | 63,5 MB | **286,6 MB** (pico 286,5) | 2,5 s |

Python (tracemalloc) pico 1,45 MB: el consumo es memoria nativa de MuPDF. Abrir no carga páginas (confirmado).
El fixture oficial es poco representativo en memoria; el segundo caso es el realista.

## 2. Errores
| ID | Sev. | Archivo / función | Pasos | Esperado | Obtenido |
|---|---|---|---|---|---|
| QA-001 | **ALTO** | `src/pdfeditor/core/document.py` · `DocumentService.save_as` (rama no incremental, `doc.save(tmp, garbage=0)`) | 1) abrir `protected.pdf` con clave; 2) rotar página 0; 3) `save_as("copia.pdf")`; 4) abrir la copia | La copia conserva el cifrado (o la UI avisa de que se guarda sin contraseña) | La copia queda **sin cifrar** (`is_encrypted=False`, no pide clave). Con `overwrite=True` (guardado incremental) sí conserva el cifrado. Pérdida silenciosa de protección. Test: `test_protected_copy_keeps_encryption` (xfail estricto; al corregir pasará a XPASS→fallo, retirar el xfail). Sugerencia: `encryption=pymupdf.PDF_ENCRYPT_KEEP` más `user_pw/owner_pw` originales, o avisar en la UI. |
| QA-002 | MEDIO | `core/document.py` · `render_page` / `close` | Abrir PDF de 500 págs con imágenes; renderizar todas (miniaturas); cerrar | Memoria acotada; liberada al cerrar | RSS 286 MB tras renderizar todas; tras `close()` sigue en ~267 MB (almacén de MuPDF, 256 MB por defecto, sin tope configurado). La UI solo renderiza las visibles, así que en uso normal será menor (no medido por la UI). Sugerencia: `pymupdf.TOOLS.store_shrink()` al cerrar o limitar el almacén. |
| QA-003 | MEDIO | `requirements.txt` (fuera de mis archivos permitidos) | `pip install PySide6` | Solo lo necesario | El metapaquete `PySide6` instala Addons y WebEngine (venv de desarrollo: PySide6 = 674 MB). La app solo usa QtCore/QtGui/QtWidgets: basta `PySide6-Essentials`. Los scripts de build ya usan Essentials; el spec excluye los módulos no usados. Atlas debe decidir si cambia requirements.txt. |
| QA-004 | BAJO | `ui/main_window.py` · rotación múltiple; `ui/thumbnails.py` | Reportado por Pixel en T-004 | — | Un paso de deshacer por página al rotar varias; miniatura apaisada deja hueco; arrastre probado solo con señal. No reverificado por QA. |
| QA-005 | BAJO | build | `console=False` en Windows | — | Sin consola no se ven errores de arranque; el modo `--smoke-test` escribe JSON con el resultado. |

No se encontraron errores CRÍTICOS. Ninguna corrección aplicada (no se modificó `src/`).

## 3. Licencias (verificadas con `pip show` / metadatos instalados)
Runtime incluido en el ejecutable:
| Componente | Versión | Licencia | Obligación |
|---|---|---|---|
| PyMuPDF (+MuPDF) | 1.28.2 | AGPL-3.0 o licencia comercial de Artifex | Distribuir el código fuente completo del editor con el ejecutable (incluida versión modificada); `LICENSE_NOTICE.md` ya lo declara. Incluir el texto AGPL-3.0 y un aviso en la app/zip con URL del fuente. |
| PySide6-Essentials | 6.12.1 | LGPL-3.0 o GPL-2/3 | Enlace dinámico (DLL/.so de Qt reemplazables) → usar **onedir** (así está el spec); incluir texto LGPL y aviso de uso de Qt; permitir reemplazar Qt. |
| shiboken6 | 6.12.1 | LGPL-3.0 o GPL | Igual que PySide6. |
| Python (CPython) | 3.13 | PSF | Incluir aviso de copyright. |
| PyInstaller (bootloader) | 6.22.3 | GPL-2.0+ con excepción para programas no libres | Sin obligaciones sobre el binario generado. |
| Bibliotecas de terceros dentro de Qt/Python (freetype, harfbuzz, libpng, OpenSSL de Python, etc.) | — | permisivas (BSD/MIT/FTL/Apache) | Incluir sus avisos; **pendiente**: generar el archivo THIRD_PARTY_NOTICES a partir de las licencias que trae cada wheel. |

Solo desarrollo/pruebas (NO van en el ejecutable, excluidas en el spec): pytest 9.2.0 (MIT), pytest-qt 4.5.0 (MIT), pypdf 7.2.0 (BSD-3), reportlab 5.1.3 (BSD), pillow 13.0.0 (MIT-CMU), cryptography 50.0.2 (Apache-2.0/BSD-3).
Compatibilidad: AGPL-3.0 (editor) es compatible con LGPL-3.0 (Qt) y con las permisivas. Cambiar a un producto cerrado exigiría licencia comercial de Artifex y de Qt.

## 4. Build portable
- `build_scripts/pdfeditor.spec`: onedir `PDFEditor`, entrada `build_scripts/launcher.py` (shim: `app.py` usa imports relativos), incluye los `.qss`, excluye módulos Qt no usados y dependencias de prueba, sin UPX.
- Linux (validación, `build_linux.sh`): build OK en 12,7 s; `dist/PDFEditor` 219 MB en disco. Se usó un venv aparte `/workspace/pdfeditor-buildenv` con Python 3.13 gestionado por uv, **solo** con PyMuPDF + PySide6-Essentials + PyInstaller (el Python del sistema no trae `libpython3.13.so`, que PyInstaller exige; `apt` no ofrece el paquete). Confirmado: pytest/reportlab/pypdf/PIL/cryptography no están en el bundle.
- Smoke test real del binario con `env -i`, PATH inexistente: abre ventana (offscreen), carga temas, abre `normal.pdf` (3 págs), renderiza 596×842, rota, guarda como, relee la copia (3 págs, rotación 90°) → exit 0, 3,1 s. Lanzado en modo normal con un PDF, sigue vivo 6 s sin errores.
- Windows: `build_windows.ps1` / `.bat` (venv, build, smoke con PATH mínimo, zip) y `smoke_windows.ps1`; workflow `.github/workflows/build-windows.yml` (job build: pytest + build + smoke; job 2 en otro runner que solo descomprime y prueba). **NO ejecutados** (la caja no tiene Windows ni pwsh).
- Wine descartado: exige instalar Wine/arquitectura i386 con sudo en la caja compartida y descargar Python de Windows + PySide6 (~1 GB); y aunque funcionara no equivale a un Windows limpio.

## 5. Pendiente
- **Prueba del .exe en Windows limpio: PENDIENTE de entorno.** Falta ejecutar el workflow (o `build_windows.ps1`) en Windows y probar en una máquina/VM sin Python ni Visual C++ Redistributable instalado (riesgo: DLL de VC++ para Qt). La prueba del segundo job usa una imagen que trae Python en disco, así que no la sustituye.
- Corregir QA-001 (Nexus) y decidir QA-003 (Atlas).
- THIRD_PARTY_NOTICES y textos AGPL/LGPL/GPL/PSF: HECHO (`licenses/`, generado con `build_scripts/gen_notices.py`, incluido en el bundle). Falta la URL pública del código fuente (AGPL).

## Revalidación tras d2251dc (Iris)
- QA-001: CERRADO. Suite 104/104; pruebas de cifrado de la copia en verde, sin xfail.
- QA-002: CERRADO. 3 rondas abrir/renderizar 500 págs con imágenes/cerrar: 281 MB tras renderizar, 267 MB tras close, estable entre rondas (sin fuga). Tras `malloc_trim(0)` baja a 53 MB: la memoria retenida es del asignador de glibc, no de MuPDF. Pico de 281 MB solo al renderizar las 500 páginas; la UI renderiza únicamente las visibles.

## T-006: validación en Windows (2026-12-02)
- Run de GitHub Actions 46935738471 (angelceab/pdf-editor): los 3 jobs OK.
  - build: suite pytest en windows-latest + build PyInstaller onedir + smoke con PATH sin Python.
  - smoke-fresh-runner: otro runner, solo descomprime el zip y hace smoke (abrir, mostrar, rotar, guardar).
  - smoke-clean-container: contenedor servercore:ltsc2022 sin Python, smoke OK.
- Correcciones: measure_open.py portable a Windows; smoke_windows.ps1 en ASCII para PowerShell 5.1.
- Entrega: release v0.1.0-preview (zip de 57 MB).
