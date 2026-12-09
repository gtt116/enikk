$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$installers = @(Get-ChildItem -LiteralPath (Join-Path $repo 'installer_output') -Filter 'Enikk-*-Setup.exe' -File)
if ($installers.Count -ne 1) { throw 'Expected exactly one installer from the Build step.' }
$installer = $installers[0]
$version = $installer.Name -replace '^Enikk-(.+)-Setup\.exe$', '$1'
$uninstallKey = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{C5C5100B-32E9-4826-B744-A0B60A4A60F4}_is1'
if (Test-Path -LiteralPath $uninstallKey) { throw 'The one-click install test requires a clean runner.' }

$fixture = Join-Path $env:RUNNER_TEMP ('enikk-release-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $fixture | Out-Null
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'install.ps1'), $installer.FullName -Destination $fixture
$serverLog = Join-Path $fixture 'http.log'
$server = Start-Process -FilePath (Join-Path $repo '.venv\Scripts\python.exe') -WorkingDirectory $fixture `
    -ArgumentList '-u', '-m', 'http.server', '0', '--bind', '127.0.0.1' `
    -RedirectStandardOutput $serverLog -WindowStyle Hidden -PassThru

try {
    $deadline = (Get-Date).AddSeconds(10)
    do {
        if ($server.HasExited) { throw "The release fixture server exited with code $($server.ExitCode)." }
        $ready = Select-String -LiteralPath $serverLog -Pattern 'Serving HTTP on 127\.0\.0\.1 port (\d+)' | Select-Object -First 1
        if (-not $ready) { Start-Sleep -Milliseconds 100 }
    } until ($ready -or (Get-Date) -gt $deadline)
    if (-not $ready) { throw 'The release fixture server did not start.' }

    $baseUrl = 'http://127.0.0.1:' + $ready.Matches[0].Groups[1].Value
    $sha256 = (Get-FileHash -LiteralPath $installer.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    @{
        tag_name = "v$version"
        assets = @(@{
            name = $installer.Name
            browser_download_url = "$baseUrl/$([uri]::EscapeDataString($installer.Name))"
            digest = "sha256:$sha256"
        })
    } | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $fixture 'release.json') -Encoding Ascii

    # Redirect only the GitHub API URL to the release fixture. Both HTTP downloads are real.
    function Invoke-RestMethod([string]$Uri, [int]$TimeoutSec) {
        if ($Uri -eq 'https://api.github.com/repos/gtt116/enikk/releases/latest') {
            $Uri = "$baseUrl/release.json"
        }
        Microsoft.PowerShell.Utility\Invoke-RestMethod -Uri $Uri -TimeoutSec $TimeoutSec
    }

    $summary = @(irm -TimeoutSec 120 "$baseUrl/install.ps1" | iex)
    $summary | Write-Host

    $installed = Get-ItemProperty -LiteralPath $uninstallKey
    if ($installed.DisplayVersion -ne $version) {
        throw "Installed version is $($installed.DisplayVersion), expected $version."
    }
    $exe = Join-Path $installed.InstallLocation 'enikk.exe'
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
        throw 'The one-click installer did not install enikk.exe.'
    }
    if (Test-Path -LiteralPath (Join-Path $installed.InstallLocation 'enikk-cli.exe')) {
        throw 'The one-click installer deployed the obsolete enikk-cli.exe.'
    }
    if ($summary -notcontains "Enikk $version installed to $($installed.InstallLocation)" -or
        $summary -notcontains "Enikk CLI: $exe") {
        throw 'The installation output did not report the actual install directory and CLI path.'
    }
    $help = & $exe --help | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or -not $help.ok -or $help.result.help -notlike 'usage:*') {
        throw 'The installed enikk.exe failed its CLI help check.'
    }
    Write-Host "One-click install verified for Enikk $version."
} finally {
    if (-not $server.HasExited) { Stop-Process -InputObject $server }
}
