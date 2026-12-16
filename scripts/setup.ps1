<#
.SYNOPSIS
  Sets up Softspoken from source. Needs no admin rights and installs nothing system-wide.

.DESCRIPTION
  Downloads a pinned uv into .tools\, lets uv fetch Python 3.12 into .tools\python and create .venv,
  installs dependencies, downloads the speech model (~640 MB, once), adds a Start Menu shortcut and starts the app.
  Re-running it is safe: finished steps are skipped.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Dev -NoStart   # contributors: adds pytest
#>
param(
    [switch]$Dev,          # also install test dependencies
    [switch]$NoModel,      # skip the model download (the app downloads it on first start instead)
    [switch]$NoShortcut,   # skip the Start Menu shortcut
    [switch]$NoStart,      # don't launch the app at the end
    [string]$Model = "parakeet-tdt-0.6b-v2-int8"
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # Invoke-WebRequest is very slow with the progress bar
$UvVersion = "0.13.16"
$Root = Split-Path -Parent $PSScriptRoot
$Uv = Join-Path $Root "scripts\uv.cmd"
$UvExe = Join-Path $Root ".tools\uv\uv.exe"

function Step($msg) { Write-Host "==> $msg" -ForegroundColor Cyan }

if (-not [Environment]::Is64BitOperatingSystem) { throw "Softspoken needs 64-bit Windows 10 or 11." }

# 1. uv (pinned, project-local)
$haveUv = (Test-Path $UvExe) -and ((& $UvExe --version) -match [regex]::Escape($UvVersion))
if (-not $haveUv) {
    Step "Downloading uv $UvVersion"
    $zip = Join-Path $env:TEMP "uv-$UvVersion.zip"
    Invoke-WebRequest "https://github.com/astral-sh/uv/releases/download/$UvVersion/uv-x86_64-pc-windows-msvc.zip" -OutFile $zip
    New-Item -ItemType Directory -Force (Split-Path $UvExe) | Out-Null
    Expand-Archive $zip -DestinationPath (Split-Path $UvExe) -Force
    Remove-Item $zip
}

# 2. Python 3.12 + dependencies into .tools\python and .venv
Step "Installing Python and dependencies (into this folder)"
$syncArgs = @("sync", "--frozen")
if ($Dev) { $syncArgs += @("--group", "dev") } else { $syncArgs += "--no-dev" }
& $Uv @syncArgs
if ($LASTEXITCODE) { throw "uv sync failed" }

# 3. Speech model
if (-not $NoModel) {
    Step "Downloading speech model $Model (once, ~640 MB)"
    & $Uv run --no-sync python -m softspoken.models $Model
    if ($LASTEXITCODE) { throw "model download failed" }
}

# 4. Start Menu shortcut
$pythonw = Join-Path $Root ".venv\Scripts\pythonw.exe"
if (-not $NoShortcut) {
    Step "Adding Start Menu shortcut"
    $lnkPath = Join-Path ([Environment]::GetFolderPath("Programs")) "Softspoken.lnk"
    $lnk = (New-Object -ComObject WScript.Shell).CreateShortcut($lnkPath)
    $lnk.TargetPath = $pythonw
    $lnk.Arguments = "-m softspoken"
    $lnk.WorkingDirectory = $Root
    $lnk.Description = "Softspoken offline dictation"
    $lnk.IconLocation = Join-Path $Root "assets\softspoken.ico"
    $lnk.Save()
}

if (-not $NoStart) {
    Step "Starting Softspoken (look for the microphone in the tray)"
    Start-Process $pythonw -ArgumentList "-m", "softspoken" -WorkingDirectory $Root
}
Write-Host "Done. Hold Ctrl+Win, speak, release." -ForegroundColor Green
