# PDF Editor — Estado del proyecto

Fase actual: 1 (visor + gestión de páginas). Estado: PLANIFICADA, pendiente de aprobar D1.

## Roles
- Atlas: arquitecto/coordinador (TASKS.json, este archivo, interfaces)
- Nexus: motor PDF (`src/pdfeditor/core/`)
- Pixel: interfaz PySide6 (`src/pdfeditor/ui/`)
- Iris: QA, pruebas y ejecutable portable (`tests/`, `build/` scripts)

## Stack
Python 3.11, PySide6 (LGPL), pytest, PyInstaller (--onedir portable; onefile a evaluar en T-006).

## Arquitectura
- `core/` no importa nada de `ui/`. La UI solo usa la API de `docs/INTERFACES.md`.
- `core/document.py` (DocumentService), `core/pages.py`, `core/history.py` (undo/redo por comandos), `core/errors.py`.
- `ui/main_window.py`, `ui/viewer.py`, `ui/thumbnails.py`, `ui/properties.py`, `ui/themes/`.
- Render en hilo de trabajo (QThreadPool); caché LRU limitada; solo páginas visibles.
- Nunca se sobrescribe el original por defecto (guardar = "Guardar como" salvo confirmación).

## Decisiones
- D1 (PENDIENTE, Angel): librería PDF. PyMuPDF es la más completa (edición de texto, render, redacción) pero es AGPL: obliga a publicar el código o comprar licencia comercial a Artifex. Alternativa permisiva: pypdfium2 (render) + pikepdf (MPL, páginas/guardado), con edición de texto mucho más limitada. Recomendación: PyMuPDF si el producto es de uso interno u open source.

## Fase 1 — criterio de salida
Abrir PDF, ver páginas con zoom y miniaturas, rotar/eliminar/insertar/reordenar páginas, deshacer/rehacer, guardar como; pruebas en verde; build portable que arranca en Windows sin Python.

## Bloqueos
- D1 sin aprobar (afecta T-001 y T-003).
