# Build the standalone Editor-only VW Cluster Tool executable.
#
# Release output:
#   dist\VWClusterTool.exe - single-file GUI (Editor-only; quick mods apply immediately)
#
# The console CLI and the optional staged Apply-tab GUI remain in tools\ for
# development and testing, but are not packaged by this release build.
#
# Requires Python 3.10+ (tested on 3.12) and PyInstaller.  If PyInstaller is
# missing, the script installs it for the current user.
$ErrorActionPreference = "Continue"
if (Get-Variable -Name PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue) {
    $PSNativeCommandUseErrorActionPreference = $false
}

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# Keep PyInstaller's one-file extraction inside the project so smoke tests work
# even when the session's normal temp directory is restricted.
$BuildTemp = Join-Path $Root '.build\temp'
New-Item -ItemType Directory -Force -Path $BuildTemp | Out-Null
$env:TEMP = $BuildTemp
$env:TMP = $BuildTemp

$Python = "python"
& $Python --version
if ($LASTEXITCODE -ne 0) { throw "Python was not found." }

$havePyInstaller = $false
& $Python -m PyInstaller --version *> $null
$havePyInstaller = ($LASTEXITCODE -eq 0)
if (-not $havePyInstaller) {
    Write-Host "PyInstaller not found; installing it for the current user..."
    & $Python -m pip install --disable-pip-version-check --user pyinstaller
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller installation failed." }
}

New-Item -ItemType Directory -Force -Path dist | Out-Null
New-Item -ItemType Directory -Force -Path .build\spec-editor-only | Out-Null
New-Item -ItemType Directory -Force -Path .build\pyi-work-gui-editor-only | Out-Null

# Trim artifacts from older multi-variant releases so dist\ holds only the
# packaged primary executable.
$OldArtifacts = @(
    'dist\VWClusterTool-WithApplyTab.exe',
    'dist\vwcluster_tool.exe',
    'dist\VWClusterTool-Portable.zip',
    'dist\VWClusterTool-WithApplyTab-Portable.zip',
    'dist\vwcluster_tool-Portable.zip'
)
foreach ($relative in $OldArtifacts) {
    $path = Join-Path $Root $relative
    if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force }
}
foreach ($relative in @('dist\portable', 'dist\VWClusterTool-Portable')) {
    $path = Join-Path $Root $relative
    if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Recurse -Force }
}

$ToolsDir = Join-Path $Root 'tools'
$AssetDir = Join-Path $Root 'assets'
$Icon = Join-Path $AssetDir 'vwcluster.ico'
$DataArg = "$AssetDir;assets"

Write-Host "Building Editor-only GUI: dist\VWClusterTool.exe"
$GuiLog = Join-Path $Root '.build\build_gui.log'
$guiOutput = & $Python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name VWClusterTool `
    --icon $Icon `
    --paths $ToolsDir --hidden-import vwcluster_gui --hidden-import vwcluster_tool --hidden-import vwcluster_sweeps `
    --add-data $DataArg `
    --distpath dist --workpath .build\pyi-work-gui-editor-only --specpath .build\spec-editor-only `
    tools\vwcluster_gui_editor_only.py 2>&1
$guiOutput | Out-File -FilePath $GuiLog -Encoding utf8
if ($LASTEXITCODE -ne 0) {
    Get-Content $GuiLog -Tail 40
    throw "GUI build failed."
}

Write-Host "Smoke-testing the GUI executable (hidden self-test)..."
foreach ($dump in @('analysis\test501.bin', 'analysis\test503_golf.bin')) {
    if (-not (Test-Path -LiteralPath (Join-Path $Root $dump))) {
        Write-Host "Skipping smoke test: $dump is not present in this checkout."
        continue
    }
    $gui = Start-Process -FilePath (Join-Path $Root 'dist\VWClusterTool.exe') `
        -ArgumentList '--self-test', $dump -PassThru -Wait
    if ($gui.ExitCode -ne 0) { throw "GUI smoke test failed for $dump." }
}

Get-Item dist\VWClusterTool.exe | Select-Object Name, Length, LastWriteTime
Write-Host "Build complete."
