<#
.SYNOPSIS
  Builds the Windows app: dist\Softspoken\ (one folder), a portable zip, and a per-user installer.

.DESCRIPTION
  Needs scripts\setup.ps1 to have run once (it fetches uv and Python). Uses PyInstaller from the "build"
  dependency group. If Inno Setup's ISCC.exe is not found, a pinned Inno Setup is installed per-user into
  .tools\innosetup (no admin). Output in dist\:
    Softspoken-<ver>-Setup.exe, Softspoken-<ver>-portable.zip, SHA256SUMS.txt

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\build.ps1
  powershell -ExecutionPolicy Bypass -File scripts\build.ps1 -NoInstaller
#>
param([switch]$NoInstaller)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$InnoVersion = "7.1.1"
$Root = Split-Path -Parent $PSScriptRoot
$Uv = Join-Path $Root "scripts\uv.cmd"
$Dist = Join-Path $Root "dist"

function Step($msg) { Write-Host "==> $msg" -ForegroundColor Cyan }

if (-not (Test-Path (Join-Path $Root ".tools\uv\uv.exe"))) {
    & (Join-Path $PSScriptRoot "setup.ps1") -NoModel -NoShortcut -NoStart
}
$Version = (Select-String -Path (Join-Path $Root "pyproject.toml") -Pattern '^version\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value

Step "Installing build dependencies"
& $Uv sync --frozen --group build
if ($LASTEXITCODE) { throw "uv sync failed" }

Step "Building dist\Softspoken (PyInstaller)"
if (Test-Path $Dist) { Remove-Item $Dist -Recurse -Force }
& $Uv run --no-sync pyinstaller --noconfirm --clean --log-level WARN `
    --distpath $Dist --workpath (Join-Path $Root "build") (Join-Path $Root "packaging\softspoken.spec")
if ($LASTEXITCODE) { throw "PyInstaller failed" }

Step "Creating portable zip"
$Zip = Join-Path $Dist "Softspoken-$Version-portable.zip"
Compress-Archive -Path (Join-Path $Dist "Softspoken") -DestinationPath $Zip -CompressionLevel Optimal

if (-not $NoInstaller) {
    $iscc = @(
        (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source,
        (Join-Path $Root ".tools\innosetup\ISCC.exe"),
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 7\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 7\ISCC.exe"
    ) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
    if (-not $iscc) {
        Step "Installing Inno Setup $InnoVersion into .tools\innosetup (per-user)"
        $tag = "is-" + $InnoVersion.Replace(".", "_")
        $exe = Join-Path $env:TEMP "innosetup-$InnoVersion-x64.exe"
        Invoke-WebRequest "https://github.com/jrsoftware/issrc/releases/download/$tag/innosetup-$InnoVersion-x64.exe" -OutFile $exe
        $dir = Join-Path $Root ".tools\innosetup"
        Start-Process $exe -Wait -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER", "/NOICONS", "/DIR=`"$dir`""
        Remove-Item $exe
        $iscc = Join-Path $dir "ISCC.exe"
        if (-not (Test-Path $iscc)) { throw "Inno Setup install failed" }
    }
    Step "Building installer with $iscc"
    & $iscc /Q "/DAppVersion=$Version" "/DSourceDir=$(Join-Path $Dist 'Softspoken')" "/DOutputDir=$Dist" (Join-Path $Root "packaging\softspoken.iss")
    if ($LASTEXITCODE) { throw "Inno Setup failed" }
}

Get-ChildItem $Dist -File | ForEach-Object { "{0}  {1}" -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.Name } |
    Set-Content (Join-Path $Dist "SHA256SUMS.txt") -Encoding ascii
Get-ChildItem $Dist -File | Format-Table Name, @{ n = "MB"; e = { [math]::Round($_.Length / 1MB, 1) } } -AutoSize
