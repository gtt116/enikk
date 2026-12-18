# Hermes 0.21.5 is source-only. Keep the upstream plugin layout for discovery.
$ErrorActionPreference = 'Stop'
$release = '2026.9.24'
$sha256 = '15b15ce4e6ec8ea424a081823709d1e17f0943e7b42b59597d24ebb94cbd1742'
$deps = Join-Path $PSScriptRoot '..\.deps'
$source = Join-Path $deps "hermes-agent-$release"
if (Test-Path -LiteralPath "$source\.enikk-ready") { return }

New-Item -ItemType Directory -Force -Path $deps | Out-Null
$archive = Join-Path $deps "hermes-agent-$release.tar.gz"
try {
    $ProgressPreference = 'SilentlyContinue'
    Invoke-WebRequest -UseBasicParsing -Uri "https://codeload.github.com/NousResearch/hermes-agent/tar.gz/refs/tags/v$release" -OutFile $archive
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash -ne $sha256) {
        throw "Unexpected checksum for Hermes v$release"
    }
    tar.exe -xzf $archive -C $deps --exclude '*/tests' --exclude '*/apps' --exclude '*/website' --exclude '*/contributors'
    if ($LASTEXITCODE) { throw "Failed to extract Hermes v$release" }
    New-Item -ItemType File -Path "$source\.enikk-ready" | Out-Null
} finally {
    if (Test-Path -LiteralPath $archive) { Remove-Item -LiteralPath $archive }
}
