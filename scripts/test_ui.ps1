# Run the browser UI suite against a disposable service-only Enikk.
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$env:ENIKK_UI = "1"
& (Join-Path $repo ".venv\Scripts\python.exe") -m pytest (Join-Path $repo "tests\ui") -q @args