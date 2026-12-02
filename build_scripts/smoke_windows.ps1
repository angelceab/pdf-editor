<#
 Smoke test del ejecutable: arranca, abre un PDF, renderiza, rota, guarda como y relee la copia.
 Se ejecuta con un PATH minimo (sin Python) para comprobar que el .exe es autonomo.
 Uso:  .\build_scripts\smoke_windows.ps1 -Exe dist\PDFEditor\PDFEditor.exe -Pdf ruta\normal.pdf
 Sale con codigo 0 si todo OK.
#>
param([Parameter(Mandatory)][string]$Exe, [Parameter(Mandatory)][string]$Pdf)
$ErrorActionPreference = "Stop"
$work = Join-Path $env:TEMP ("pdfeditor_smoke_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $work | Out-Null
$out = Join-Path $work "salida.pdf"; $json = Join-Path $work "resultado.json"

# PATH minimo: sin Python, para que cualquier dependencia no empaquetada falle.
$env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
if (Get-Command python -ErrorAction SilentlyContinue) { throw "python sigue en PATH: la prueba no es valida" }

$p = Start-Process -FilePath $Exe -ArgumentList @("--smoke-test", "`"$Pdf`"", "`"$out`"", "`"$json`"") `
     -Wait -PassThru -WindowStyle Hidden
if (Test-Path $json) { Get-Content $json -Raw | Write-Host }
if ($p.ExitCode -ne 0) { Write-Error "Smoke test FALLO (codigo $($p.ExitCode))"; exit 1 }
if (-not (Test-Path $out)) { Write-Error "No se genero el PDF guardado"; exit 1 }
Write-Host "SMOKE OK ($((Get-Item $out).Length) bytes guardados)"

# OCR offline con los modelos empaquetados (spa + eng)
$ocrJson = Join-Path $work "ocr.json"
$q = Start-Process -FilePath $Exe -ArgumentList @("--ocr-smoke", "`"$ocrJson`"") -Wait -PassThru -WindowStyle Hidden
if (Test-Path $ocrJson) { Get-Content $ocrJson -Raw | Write-Host }
if ($q.ExitCode -ne 0) { Write-Error "OCR smoke FALLO (codigo $($q.ExitCode))"; exit 1 }
Write-Host "OCR OK"

# Exportar a Word (pdf2docx + OpenCV sin FFmpeg)
$docxJson = Join-Path $work "docx.json"
$r = Start-Process -FilePath $Exe -ArgumentList @("--docx-smoke", "`"$docxJson`"") -Wait -PassThru -WindowStyle Hidden
if (Test-Path $docxJson) { Get-Content $docxJson -Raw | Write-Host }
if ($r.ExitCode -ne 0) { Write-Error "DOCX smoke FALLO (codigo $($r.ExitCode))"; exit 1 }
Write-Host "DOCX OK"
exit 0
