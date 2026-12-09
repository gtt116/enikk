& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    $tempDir = Join-Path ([IO.Path]::GetTempPath()) ('enikk-install-' + [guid]::NewGuid())
    New-Item -ItemType Directory -Path $tempDir | Out-Null
    $setupPath = Join-Path $tempDir 'Enikk-Setup.exe'
    $logPath = Join-Path $tempDir 'setup.log'
    $previousTls = [Net.ServicePointManager]::SecurityProtocol
    try {
        [Net.ServicePointManager]::SecurityProtocol = $previousTls -bor [Net.SecurityProtocolType]::Tls12
        $release = Invoke-RestMethod -TimeoutSec 120 -Uri 'https://api.github.com/repos/gtt116/enikk/releases/latest'
        $installers = @($release.assets | Where-Object { $_.name -match '^Enikk-[0-9][a-z0-9.+-]*-Setup\.exe$' })
        if ($installers.Count -ne 1) {
            throw "Expected one Enikk installer in release $($release.tag_name), found $($installers.Count)."
        }
        $installer = $installers[0]
        if ($installer.digest -notmatch '^sha256:[a-f0-9]{64}$') {
            throw "GitHub did not provide a SHA-256 digest for $($installer.name)."
        }

        Write-Host "Downloading $($installer.name)..."
        Invoke-WebRequest -UseBasicParsing -TimeoutSec 600 -Uri $installer.browser_download_url -OutFile $setupPath
        $sha256 = (Get-FileHash -LiteralPath $setupPath -Algorithm SHA256).Hash
        if ("sha256:$sha256" -ne $installer.digest) {
            throw "SHA-256 verification failed for $($installer.name)."
        }

        Write-Host "Installing Enikk $($release.tag_name)..."
        $setup = Start-Process -FilePath $setupPath -WindowStyle Hidden -Wait -PassThru -ArgumentList @(
            '/SP-', '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=`"$logPath`""
        )
        if ($setup.ExitCode -ne 0) {
            if (Test-Path -LiteralPath $logPath) { Get-Content -LiteralPath $logPath -Tail 30 | Write-Host }
            throw "Enikk installer exited with code $($setup.ExitCode)."
        }

        $registry = [Microsoft.Win32.RegistryKey]::OpenBaseKey('LocalMachine', 'Registry64')
        try {
            $installed = $registry.OpenSubKey('SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{C5C5100B-32E9-4826-B744-A0B60A4A60F4}_is1')
            if (-not $installed) { throw 'Enikk installation details were not found in the registry.' }
            try {
                $installDir = $installed.GetValue('InstallLocation')
                $version = $installed.GetValue('DisplayVersion')
            } finally {
                $installed.Dispose()
            }
        } finally {
            $registry.Dispose()
        }
        if (-not $installDir -or -not $version) { throw 'Enikk installation details are incomplete.' }
        $exe = Join-Path $installDir 'enikk.exe'
        if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw "The installed executable was not found at $exe." }
        Write-Output "Enikk $version installed to $installDir"
        Write-Output "Enikk CLI: $exe"
    } finally {
        [Net.ServicePointManager]::SecurityProtocol = $previousTls
        Remove-Item -LiteralPath $setupPath, $logPath -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $tempDir -ErrorAction SilentlyContinue
    }
}
