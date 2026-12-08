param([switch]$SkipDesktop)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$dist = Join-Path $repo 'dist\enikk'
$cli = Join-Path $dist 'enikk-cli.exe'
$python = Join-Path $repo '.venv\Scripts\python.exe'

$previousCli = $env:ENIKK_CLI
try {
    $env:ENIKK_CLI = $cli
    $clientTests = Join-Path $repo 'tests\test_cli_smoke.py'
    & $python -m pytest $clientTests -q -o log_cli=false
    if ($LASTEXITCODE -ne 0) {
        throw 'Packaged client smoke tests failed.'
    }
} finally {
    $env:ENIKK_CLI = $previousCli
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
