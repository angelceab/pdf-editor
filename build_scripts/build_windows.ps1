<#
 Construye el PDF Editor portable para Windows (PyInstaller onedir) y ejecuta un smoke test.
 Requisitos en la máquina de BUILD: Python 3.11+ (64 bits) en PATH. La máquina de DESTINO no necesita Python.
 Uso (PowerShell, desde la raíz del repo):  .\build_scripts\build_windows.ps1 [-SkipSmoke]
 Resultado: dist\PDFEditor\PDFEditor.exe  y  dist\PDFEditor-portable-win64.zip
#>
param([switch]$SkipSmoke)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$venv = ".venv-build"
if (-not (Test-Path "$venv\Scripts\python.exe")) { python -m venv $venv }
$py = "$venv\Scripts\python.exe"
& $py -m pip install --upgrade pip
# Runtime mínimo (PySide6-Essentials basta: solo se usan QtCore/QtGui/QtWidgets) + PyInstaller.
& $py -m pip install -r requirements.txt "pyinstaller>=6"
if ($LASTEXITCODE -ne 0) { throw "pip install falló" }

# Modelos OCR (solo en build; el editor no usa red)
& $py build_scripts\fetch_tessdata.py
if ($LASTEXITCODE -ne 0) { throw "fetch_tessdata falló" }
& $py build_scripts\gen_notices.py
if ($LASTEXITCODE -ne 0) { throw "gen_notices falló" }

if (Test-Path "dist\PDFEditor") { Remove-Item -Recurse -Force "dist\PDFEditor" }
if (Test-Path "build\pyi") { Remove-Item -Recurse -Force "build\pyi" }
& $py -m PyInstaller build_scripts\pdfeditor.spec --noconfirm --distpath dist --workpath build\pyi
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falló" }
$exe = (Resolve-Path "dist\PDFEditor\PDFEditor.exe").Path
Write-Host "OK: $exe"

if (-not $SkipSmoke) {
    # PDF sintético para el smoke test (dependencias de prueba solo en el venv de build, no en el .exe)
    & $py -m pip install "reportlab>=4" "pypdf>=4" "pillow>=10" "cryptography>=42"
    $fx = Join-Path $env:TEMP "pdfeditor_smoke_fixtures"
    & $py tests\fixtures\make_fixtures.py $fx | Out-Null
    & (Join-Path $PSScriptRoot "smoke_windows.ps1") -Exe $exe -Pdf (Join-Path $fx "normal.pdf")
    if ($LASTEXITCODE -ne 0) { throw "smoke test falló" }
}

Compress-Archive -Path "dist\PDFEditor" -DestinationPath "dist\PDFEditor-portable-win64.zip" -Force
Write-Host "ZIP: dist\PDFEditor-portable-win64.zip"
