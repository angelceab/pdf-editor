# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec — PDF Editor, portable onedir (carpeta dist/PDFEditor/).
# Uso:  pyinstaller build_scripts/pdfeditor.spec --noconfirm --distpath dist --workpath build/pyi
# onedir (no onefile): Qt (LGPL) queda enlazado dinámicamente (DLL/.so reemplazables) y arranca más rápido.
from pathlib import Path
import glob

ROOT = Path(SPECPATH).resolve().parent  # SPECPATH = carpeta de este .spec
SRC = ROOT / "src"

# Módulos de Qt que la app no usa (reduce tamaño y superficie de licencias). Solo se
# importan QtCore/QtGui/QtWidgets.
EXCLUDE_QT = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.QtWebChannel", "PySide6.QtWebSockets", "PySide6.QtWebView",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtQuick3D",
    "PySide6.QtQuickControls2", "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtCharts",
    "PySide6.QtDataVisualization", "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
    "PySide6.QtNetwork", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtPdf",
    "PySide6.QtPdfWidgets", "PySide6.QtBluetooth", "PySide6.QtNfc", "PySide6.QtPositioning",
    "PySide6.QtSensors", "PySide6.QtSerialPort", "PySide6.QtSvg", "PySide6.QtSvgWidgets",
    "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtDesigner", "PySide6.QtHelp",
    "PySide6.QtRemoteObjects", "PySide6.QtScxml", "PySide6.QtStateMachine",
    "PySide6.QtTextToSpeech", "PySide6.QtSpatialAudio", "PySide6.QtGraphs",
]
# Dependencias de prueba/desarrollo: nunca van en el ejecutable.
EXCLUDE_TEST = [
    "pytest", "pytestqt", "_pytest", "pypdf", "reportlab", "PIL", "cryptography",
    "tkinter", "unittest", "pydoc", "doctest", "setuptools", "pip",
    "fire", "termcolor",  # solo la CLI de pdf2docx
]
# numpy NO se excluye: lo necesita OpenCV, que pdf2docx importa al exportar a Word (D7).
from PyInstaller.utils.hooks import collect_submodules
DOCX_IMPORTS = collect_submodules("pdf2docx", filter=lambda m: not m.endswith(".main")) + ["docx"]

if len(glob.glob(str(ROOT / "third_party" / "tessdata" / "*.traineddata"))) < 2:
    raise SystemExit("Faltan modelos OCR: ejecuta python build_scripts/fetch_tessdata.py")

a = Analysis(
    [str(ROOT / "build_scripts" / "launcher.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=[(str(SRC / "pdfeditor" / "ui" / "themes" / "*.qss"), "pdfeditor/ui/themes"),
           (str(ROOT / "licenses" / "*.txt"), "licenses"),
           # Modelos OCR spa/eng (Apache-2.0). Descargar antes con build_scripts/fetch_tessdata.py.
           (str(ROOT / "third_party" / "tessdata" / "*.traineddata"), "tessdata")],
    hiddenimports=["pdfeditor.app", "pdfeditor.core.document", "pdfeditor.core.pages",
                   "pdfeditor.core.history", "pdfeditor.core.errors"] + DOCX_IMPORTS,
    hookspath=[],
    runtime_hooks=[],
    excludes=EXCLUDE_QT + EXCLUDE_TEST,
    noarchive=False,
)
# D7: FFmpeg (LGPL, ~41 MB) viene con OpenCV pero pdf2docx no usa vídeo.
a.binaries = [b for b in a.binaries if "opencv_videoio_ffmpeg" not in b[0]]
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="PDFEditor",
    debug=False,
    strip=False,
    upx=False,          # UPX rompe DLL de Qt y dispara antivirus
    console=False,      # aplicación de ventanas (sin consola en Windows)
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="PDFEditor")
