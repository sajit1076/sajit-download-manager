# Installs the newest Sajit Download Manager (SDM) from GitHub Releases:
#   irm https://raw.githubusercontent.com/sajit1076/sajit-download-manager/main/install.ps1 | iex
function Install-SDM {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'  # much faster downloads in Windows PowerShell
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072  # TLS 1.2
    $repo = 'sajit1076/sajit-download-manager'
    $folder = Join-Path $env:TEMP ('sdm-' + [guid]::NewGuid())
    try {
        # GitHub allows few API requests per IP address, so SDM also installs without the checksum
        $url, $digest = "https://github.com/$repo/releases/latest/download/SDM-Setup.exe", ''
        try {
            $release = Invoke-RestMethod "https://api.github.com/repos/$repo/releases/latest" -UseBasicParsing
            $asset = $release.assets | Where-Object { $_.name -eq 'SDM-Setup.exe' } | Select-Object -First 1
            if ($asset.digest -like 'sha256:*') { $url, $digest = $asset.browser_download_url, $asset.digest.Substring(7) }
        } catch { }

        Write-Host 'Downloading SDM...'
        New-Item -ItemType Directory $folder | Out-Null
        $setup = Join-Path $folder 'SDM-Setup.exe'
        Invoke-WebRequest $url -OutFile $setup -UseBasicParsing
        if (-not $digest) {
            Write-Host 'GitHub is busy, so the checksum was not checked.' -ForegroundColor Yellow
        } elseif ((Get-FileHash $setup -Algorithm SHA256).Hash -ne $digest) {
            throw 'The downloaded file is damaged. Please try again.'
        }

        Write-Host 'Installing (SDM will also start with Windows; you can turn that off in Task Manager > Startup apps)...'
        try {
            $run = Start-Process $setup -ArgumentList '/SILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait -PassThru
        } catch {
            throw "Windows did not start the installer: $($_.Exception.Message) SDM is not code signed yet, so Smart App Control can block it."
        }
        if ($run.ExitCode -ne 0) { throw "The installer stopped with code $($run.ExitCode)." }

        Write-Host 'SDM is installed.' -ForegroundColor Green
        $xpi = Join-Path $env:LOCALAPPDATA 'Programs\SDM\sdm-firefox.xpi'
        $firefox = 'HKCU:', 'HKLM:' | ForEach-Object {
            (Get-ItemProperty "$_\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\firefox.exe" -ErrorAction SilentlyContinue).'(default)'
        } | Where-Object { $_ } | Select-Object -First 1
        if ($firefox -and (Test-Path $xpi)) {
            Write-Host 'Click Add in Firefox to turn on the extension.'
            Start-Process $firefox -ArgumentList "`"$xpi`""
        }
        $guide = Join-Path $env:LOCALAPPDATA 'Programs\SDM\BROWSER-SETUP.html'
        if (Test-Path $guide) { Invoke-Item $guide }
    } catch {
        Write-Host "SDM was not installed. $($_.Exception.Message)" -ForegroundColor Red
    } finally {
        if (Test-Path $folder) { Remove-Item $folder -Recurse -Force -ErrorAction SilentlyContinue }
    }
}
Install-SDM
