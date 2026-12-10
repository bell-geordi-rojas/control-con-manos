# Genera el programa (.exe) y el instalador.
# Requisitos: Python con las librerias de requirements.txt, pyinstaller e Inno Setup 6.
#   .\build.ps1 -Python C:\ruta\al\python.exe -Out C:\ruta\de\salida
param(
    [string]$Python = "python",
    [string]$Out = "$env:USERPROFILE\manos_build"   # fuera de Documentos
)
$ErrorActionPreference = "Stop"
$src = $PSScriptRoot
$env:PYTHONDONTWRITEBYTECODE = "1"
New-Item -ItemType Directory -Force $Out | Out-Null

$model = "$Out\hand_landmarker.task"
if (-not (Test-Path $model)) {
    Invoke-WebRequest -UseBasicParsing -OutFile $model `
        "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task"
}

& $Python -m PyInstaller --noconfirm --windowed --name ControlConManos `
    --distpath "$Out\dist" --workpath "$Out\work" --specpath $Out `
    --collect-all mediapipe --add-data "$model;." "$src\hand_tracking.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller fallo" }

$iscc = Get-Item "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" -ErrorAction SilentlyContinue |
    Select-Object -First 1
if (-not $iscc) { throw "Falta Inno Setup 6: winget install JRSoftware.InnoSetup" }
& $iscc.FullName "/DDist=$Out\dist\ControlConManos" "/O$Out\instalador" "$src\installer.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup fallo" }
