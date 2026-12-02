"""Descarga los modelos de OCR (tessdata_fast, Apache-2.0) que se empaquetan en el portable.

Solo se usa al COMPILAR (el editor nunca accede a la red). Verifica SHA-256 fijados.
PyMuPDF trae el motor Tesseract integrado en MuPDF: basta con los .traineddata, no hace
falta tesseract.exe. Uso: python build_scripts/fetch_tessdata.py [destino]
"""
from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

BASE = "https://github.com/tesseract-ocr/tessdata_fast/raw/main/"
FILES = {
    "eng.traineddata": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    "spa.traineddata": "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464",
}
DEFAULT = Path(__file__).resolve().parent.parent / "third_party" / "tessdata"


def main(dest: Path = DEFAULT) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    for name, sha in FILES.items():
        f = dest / name
        if not (f.exists() and hashlib.sha256(f.read_bytes()).hexdigest() == sha):
            data = urllib.request.urlopen(BASE + name, timeout=120).read()
            got = hashlib.sha256(data).hexdigest()
            if got != sha:
                sys.exit(f"SHA-256 inesperado en {name}: {got}")
            f.write_bytes(data)
        print(f"OK {f} ({f.stat().st_size} bytes)")
    return dest


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT)
