param([switch]$SkipDesktop)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$repo = Split-Path -Parent $PSScriptRoot
$dist = Join-Path $repo 'dist\enikk'
$cli = Join-Path $dist 'enikk-cli.exe'
$python = Join-Path $repo '.venv\Scripts\python.exe'

$helpResponse = & $cli --help | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or -not $helpResponse.ok) {
    throw 'Packaged CLI help failed.'
}

$missingHome = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
$missingResponse = & $cli --home-dir $missingHome windows list | ConvertFrom-Json
if ($LASTEXITCODE -ne 1 -or $missingResponse.error.code -ne 'ENIKK_UNAVAILABLE') {
    throw 'Packaged CLI did not report the missing runtime.'
}

@'
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from enikk.automation_runtime import publish

with TemporaryDirectory() as home:
    publish(Path(home) / "automation-runtime.json", 1, "a" * 64, "cli-smoke-fixture")
    run = subprocess.run([sys.argv[1], "--home-dir", home, "windows", "list"],
                         capture_output=True, timeout=15)
    assert run.returncode == 1 and json.loads(run.stdout)["error"]["code"] == "VERSION_MISMATCH"
'@ | & $python - $cli
if ($LASTEXITCODE -ne 0) {
    throw 'Packaged CLI could not discover the protected runtime.'
}
Write-Host 'Packaged CLI smoke tests passed.'

$previousMcpExe = $env:ENIKK_MCP_EXE
try {
    $env:ENIKK_MCP_EXE = $cli
    $mcpTests = Join-Path $repo 'tests\test_mcp_server.py'
    & $python -m pytest $mcpTests -k test_stdio_tools_with_daemon_unavailable -q
    if ($LASTEXITCODE -ne 0) {
        throw 'Packaged MCP server failed its stdio smoke test.'
    }
} finally {
    $env:ENIKK_MCP_EXE = $previousMcpExe
}

if ($SkipDesktop) {
    return
}
if (Get-Process -Name enikk -ErrorAction SilentlyContinue) {
    throw 'An Enikk process is already running. Use -SkipDesktop to check the packaged clients.'
}

$startedAt = [DateTime]::UtcNow
$exePath = Join-Path $dist 'enikk.exe'
$proc = Start-Process -FilePath $exePath -WorkingDirectory $dist -WindowStyle Hidden -PassThru
try {
    Start-Sleep -Seconds 10
    foreach ($name in @('enikk_crash.log', 'enikk_error.log')) {
        $path = Join-Path $dist $name
        if (Test-Path -LiteralPath $path) {
            $log = Get-Item -LiteralPath $path
            if ($log.LastWriteTimeUtc -ge $startedAt -and $log.Length -gt 0) {
                $content = Get-Content -LiteralPath $path -Raw
                throw "Packaged desktop startup failed ($name).$([Environment]::NewLine)$content"
            }
        }
    }
    if ($proc.HasExited -and $proc.ExitCode -ne 0) {
        throw "Packaged desktop launcher exited with code $($proc.ExitCode)."
    }
    Write-Host 'Packaged desktop startup smoke test passed.'
} finally {
    if (-not $proc.HasExited) {
        Stop-Process -InputObject $proc -Force -ErrorAction SilentlyContinue
    }
}
