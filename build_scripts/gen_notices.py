"""Genera licenses/ con THIRD_PARTY_NOTICES.txt y los textos completos de licencia.

Se ejecuta con el Python del entorno de build (el que contiene las
dependencias de runtime). Uso: python build_scripts/gen_notices.py [salida]
"""
from __future__ import annotations

import importlib.metadata as md
import shutil
import sys
from pathlib import Path

RUNTIME = ["pymupdf", "PySide6_Essentials", "shiboken6",
           # Exportar a Word (D7): licencias permisivas; se copian sus textos completos.
           "pdf2docx", "python-docx", "lxml", "opencv-python-headless", "numpy", "fonttools",
           "typing_extensions"]
LICENSE_HINTS = ("license", "licence", "copying", "notice", "authors")
COMMON = Path("/usr/share/common-licenses")
TEXTS = {"AGPL-3.0.txt": "AGPL-3.0", "LGPL-3.0.txt": "LGPL-3", "GPL-3.0.txt": "GPL-3",
         "Apache-2.0.txt": "Apache-2.0"}
SOURCE_URL = "https://github.com/angelceab/pdf-editor"  # AGPL: enlace al código fuente

HEADER = """PDF Editor - Avisos de terceros
================================
PDF Editor se distribuye bajo AGPL-3.0 (requerido por PyMuPDF).
Código fuente completo: {url}

Qt for Python (PySide6/shiboken6) se usa bajo LGPL-3.0, enlazado
dinámicamente (distribución onedir): el usuario puede reemplazar las
bibliotecas Qt incluidas por otras versiones compatibles.
Avisos de componentes de terceros de Qt:
https://doc.qt.io/qt-6/licenses-used-in-qt.html

"""


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    lines = [HEADER.format(url=SOURCE_URL)]
    for name in RUNTIME:
        d = md.distribution(name)
        lic = d.metadata.get("License-Expression") or d.metadata.get("License", "")
        lines.append(f"- {d.metadata['Name']} {d.version}: {lic.splitlines()[0] if lic else 'ver metadatos'}")
        lines.append(f"  {d.metadata.get('Home-page') or d.metadata.get('Project-URL', '')}")
    py_lic = Path(sys.base_prefix) / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "LICENSE.txt"
    if not py_lic.exists():  # Windows
        py_lic = Path(sys.base_prefix) / "LICENSE.txt"
    lines.append(f"- CPython {sys.version.split()[0]}: PSF-2.0 (ver Python-LICENSE.txt)")
    lines.append("- Tesseract OCR (motor integrado en MuPDF/PyMuPDF): Apache-2.0 (ver Apache-2.0.txt)")
    lines.append("  https://github.com/tesseract-ocr/tesseract")
    lines.append("- Modelos tessdata_fast eng/spa (carpeta tessdata/): Apache-2.0 (ver Apache-2.0.txt)")
    lines.append("  https://github.com/tesseract-ocr/tessdata_fast")
    lines.append("- PyInstaller bootloader: GPL-2.0 con excepción de bootloader (sin obligaciones sobre el binario)")
    lines.append("- OpenCV se distribuye sin opencv_videoio_ffmpeg (FFmpeg no se incluye)")
    lines.append("\nTextos de licencia de cada paquete: THIRD_PARTY_LICENSES.txt")
    lines.append("\nTextos completos: AGPL-3.0.txt, LGPL-3.0.txt, GPL-3.0.txt, Apache-2.0.txt, Python-LICENSE.txt")
    (out / "THIRD_PARTY_NOTICES.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    shutil.copy(py_lic, out / "Python-LICENSE.txt")
    texts = []
    for name in RUNTIME:
        d = md.distribution(name)
        for f in d.files or []:
            fn = f.name.lower()
            if any(h in fn for h in LICENSE_HINTS) and not fn.endswith((".py", ".pyi", ".pyc")):
                try:
                    body = f.locate().read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                texts.append(f"===== {d.metadata['Name']} {d.version}: {f} =====\n{body.strip()}\n")
    (out / "THIRD_PARTY_LICENSES.txt").write_text("\n".join(texts), encoding="utf-8")
    for dst, src in TEXTS.items():
        p = COMMON / src
        if p.exists():
            shutil.copy(p, out / dst)
        elif not (out / dst).exists():
            sys.exit(f"Falta el texto {dst}: cópialo a {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "licenses")
