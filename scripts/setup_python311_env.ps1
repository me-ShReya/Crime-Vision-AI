# Python 3.11 environment setup for Crime Vision AI
# Creates no files outside the project; installs only into backend\.venv
#
# Usage:  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_python311_env.ps1

$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$py   = Join-Path $root 'backend\.venv\Scripts\python.exe'

if (-not (Test-Path $py)) {
    throw "Virtual environment not found at $py. Create it with: py -3.11 -m venv backend\.venv"
}

Write-Host "Interpreter: $py" -ForegroundColor DarkGray
& $py -V
Write-Host ""

function Invoke-Stage {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string[]]$Packages
    )

    Write-Host "=== $Name ===" -ForegroundColor Cyan
    Write-Host "    $($Packages -join ' ')" -ForegroundColor DarkGray

    & $py -m pip install --disable-pip-version-check --no-input @Packages
    if ($LASTEXITCODE -ne 0) {
        throw "Stage '$Name' failed with exit code $LASTEXITCODE"
    }
    Write-Host ""
}

# Order matters: torch before transformers so the framework is detected,
# and imaging libraries before the model packages that import them.
Invoke-Stage -Name 'web layer' -Packages @(
    'fastapi',
    'uvicorn[standard]',
    'python-multipart',
    'sqlalchemy',
    'pydantic>=2',
    'pydantic-settings',
    'PyJWT',
    'bcrypt',
    'python-dotenv'
)

Invoke-Stage -Name 'torch (CPU)' -Packages @(
    'torch',
    'torchvision',
    'torchaudio'
)

Invoke-Stage -Name 'imaging' -Packages @(
    'opencv-python',
    'pillow',
    'numpy>=2.0,<2.8'
)

Invoke-Stage -Name 'models' -Packages @(
    'insightface',
    'onnxruntime',
    'faster-whisper',
    'ultralytics',
    'transformers',
    'speechbrain'
)

Invoke-Stage -Name 'output and tests' -Packages @(
    'reportlab',
    'pytest',
    'httpx'
)

Write-Host "=== verification ===" -ForegroundColor Cyan
& $py -c @"
import importlib
mods = ['fastapi','uvicorn','sqlalchemy','pydantic','jwt','bcrypt',
        'torch','torchvision','torchaudio','cv2','numpy','PIL',
        'insightface','onnxruntime','faster_whisper','ultralytics','transformers',
        'speechbrain','reportlab','pytest','httpx']
bad = []
for m in mods:
    try:
        importlib.import_module(m)
    except Exception as exc:
        bad.append(f'{m}: {exc}')
print('imported:', len(mods) - len(bad), '/', len(mods))
for b in bad:
    print('  FAILED', b)
raise SystemExit(1 if bad else 0)
"@

if ($LASTEXITCODE -ne 0) {
    throw "Import verification failed"
}

& $py -m pip freeze > (Join-Path $root 'backend\requirements.lock.txt')

Write-Host ""
Write-Host "All stages complete. Lock file written to backend\requirements.lock.txt" -ForegroundColor Green
