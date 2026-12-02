# PDF Editor — Estado del proyecto

Fase actual: 3. Completadas: T-201, T-202, T-204, T-206A, imprimir y comprimir/exportar imágenes de T-205. T-203 completada. Activas: diálogo Word T-205 (Pixel), T-206B (Iris, incluye exclusión FFmpeg).

## Roles
- Atlas: arquitecto/coordinador (TASKS.json, este archivo, interfaces)
- Nexus: motor PDF (`src/pdfeditor/core/`)
- Pixel: interfaz PySide6 (`src/pdfeditor/ui/`)
- Iris: QA, pruebas y ejecutable portable (`tests/`, `build/` scripts)

## Stack
Python 3.11, PyMuPDF (AGPL), PySide6 (LGPL), pytest, PyInstaller (--onedir portable; onefile a evaluar en T-006).

## Arquitectura
- `core/` no importa nada de `ui/`. La UI solo usa la API de `docs/INTERFACES.md`.
- `core/document.py` (DocumentService), `core/pages.py`, `core/history.py` (undo/redo por comandos), `core/errors.py`.
- `ui/main_window.py`, `ui/viewer.py`, `ui/thumbnails.py`, `ui/properties.py`, `ui/themes/`.
- Render en hilo de trabajo (QThreadPool); caché LRU limitada; solo páginas visibles.
- Nunca se sobrescribe el original por defecto (guardar = "Guardar como" salvo confirmación).

## Decisiones
- D1 (DECIDIDA 01/12/2026): motor PyMuPDF (fitz). Razón: única opción madura con edición real de texto/imágenes, render rápido y preservación del contenido no tocado. Implica licencia AGPL-3.0 para el editor: se distribuye gratis con su código fuente. Si en el futuro se quiere cerrar el código, hará falta licencia comercial de Artifex o migrar a pypdfium2+pikepdf.
- D2: sin servicios de IA ni red dentro del editor.
- D3: activación secuencial de agentes; solo una tarea activa salvo dependencia nula.
- D4 (definitiva): GitHub se conecta en el chat privado de Angel con Iris; Iris crea el repo público y ejecuta el build Windows (T-006). Nadie más lo reabre.
- D5: OCR offline con Tesseract (Apache-2.0) empaquetado; editar texto escaneado = cubrir región + insertar texto nuevo (no se recupera la fuente exacta). Formas y texto nuevo como anotaciones editables, aplanables al guardar.
- D6 (Angel, 02/12): sin tiempos muertos. Cada reporte termina con "Continúa: @Agente — T-xxx". El siguiente arranca sin esperar a que Angel pregunte. Se permite trabajo en paralelo si no hay dependencia.
- D7 (02/12): exportar a Word con pdf2docx (MIT), conserva tablas; excluir FFmpeg de OpenCV (portable ~+53 MB). Opción ligera descartada.

## Fase 1 — criterio de salida
Abrir PDF, ver páginas con zoom y miniaturas, rotar/eliminar/insertar/reordenar páginas, deshacer/rehacer, guardar como; pruebas en verde; build portable que arranca en Windows sin Python.

## Bloqueos
- Ninguno.
