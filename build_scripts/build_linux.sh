#!/usr/bin/env bash
# Build de validación en Linux (el .exe de Windows se construye en Windows: build_windows.ps1/.bat).
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-.venv/bin/python}"
rm -rf build/pyi dist/PDFEditor
"$PY" -m PyInstaller build_scripts/pdfeditor.spec --noconfirm --distpath dist --workpath build/pyi
echo "OK: dist/PDFEditor/PDFEditor"
