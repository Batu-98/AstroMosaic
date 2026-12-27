param([string]$Python = "", [switch]$DesktopCheck, [string]$StarCatalog = "")

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Push-Location $projectRoot
$previousPath = $env:Path
$previousCache = $env:PYINSTALLER_CONFIG_DIR
try {
    if (-not $Python) {
        $Python = poetry env info --executable
        if ($LASTEXITCODE -ne 0 -or -not $Python) {
            throw 'Sync the locked build environment first or pass its Python executable.'
        }
    }
    $Python = (Resolve-Path -LiteralPath $Python).Path
    & $Python -c "import PyInstaller, rawpy, seiza; from imagecodecs import _cms, _imcd, _jpeg8; from PySide6 import QtCore"
    if ($LASTEXITCODE -ne 0) {
        throw 'Sync the locked main/build environment with the desktop and gaia extras.'
    }
    # The R8 star catalog is a separately licensed data component built by
    # tools/build_star_catalog.py; it is not versioned, so a clean checkout names it.
    if (-not $DesktopCheck) {
        if (-not $StarCatalog) { $StarCatalog = Join-Path $projectRoot '.tooling/r8-catalog/catalog' }
        if (-not (Test-Path -LiteralPath (Join-Path $StarCatalog 'manifest.json'))) {
            throw "Star catalog component not found: $StarCatalog (pass -StarCatalog)."
        }
        $StarCatalog = (Resolve-Path -LiteralPath $StarCatalog).Path
        & $Python -c "import sys; from pathlib import Path; from astromosaic.astrometry.star_catalog import StarCatalog; print('Star catalog', StarCatalog.open(Path(sys.argv[1])).version)" $StarCatalog
        if ($LASTEXITCODE -ne 0) { throw "The star catalog component failed its checks: $StarCatalog" }
    }
    $distPath = Join-Path $projectRoot 'dist/windows'
    $workPath = Join-Path $projectRoot 'build/windows'
    if ($DesktopCheck) { $distPath = Join-Path $workPath 'checks' }
    foreach ($directory in @('dist', 'build', 'dist/windows', 'build/windows',
            'dist/windows/AstroMosaic', 'dist/windows/astromosaic-cli',
            'build/windows/AstroMosaic', 'build/windows/astromosaic-cli', 'build/windows/cache',
            'build/windows/checks', 'build/windows/checks/astromosaic-desktop-check',
            'build/windows/astromosaic-desktop-check')) {
        $path = Join-Path $projectRoot $directory
        if ((Test-Path -LiteralPath $path) -and
            ((Get-Item -LiteralPath $path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Expected a workspace directory for the build output: $path"
        }
    }
    New-Item -ItemType Directory -Force -Path $distPath, $workPath | Out-Null
    $env:Path = "$env:SystemRoot\System32;$env:SystemRoot"
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $workPath 'cache'
    $srgbProfile = Join-Path $projectRoot 'src/astromosaic/io/sRGB2014.icc'
    $common = @(
        '-m', 'PyInstaller', '--onedir', '--clean', '--noconfirm', '--noupx',
        '--distpath', $distPath, '--workpath', $workPath, '--specpath', $workPath,
        '--copy-metadata', 'astromosaic', '--copy-metadata', 'seiza',
        '--add-data', "${srgbProfile}:astromosaic/io",
        '--hidden-import', 'imagecodecs._imcd',
        '--hidden-import', 'imagecodecs._cms',
        '--hidden-import', 'imagecodecs._deflate',
        '--hidden-import', 'imagecodecs._jpeg8',
        '--hidden-import', 'imagecodecs._shared',
        '--hidden-import', 'imagecodecs._shared_cython',
        '--exclude-module', 'tkinter'
    )
    if ($DesktopCheck) {
        & $Python @common --console --name astromosaic-desktop-check packaging/check-windows-desktop.py
        if ($LASTEXITCODE -ne 0) { throw 'The desktop acceptance executable failed to build.' }
        return
    }
    & $Python @common --windowed --name AstroMosaic src/astromosaic/ui/__main__.py
    if ($LASTEXITCODE -ne 0) { throw 'The desktop bundle failed to build.' }
    & $Python @common --console --name astromosaic-cli `
        --exclude-module PySide6 --exclude-module shiboken6 src/astromosaic/__main__.py
    if ($LASTEXITCODE -ne 0) { throw 'The CLI bundle failed to build.' }
    foreach ($bundle in @('AstroMosaic', 'astromosaic-cli')) {
        $bundlePath = Join-Path $distPath $bundle
        # OpenCV loads its FFmpeg video plugin lazily. AstroMosaic does not use
        # video I/O, so the LGPL FFmpeg build is left out of the distribution.
        Get-ChildItem -LiteralPath (Join-Path $bundlePath '_internal') -Recurse -File |
            Where-Object { $_.Name -like 'opencv_videoio_ffmpeg*.dll' } |
            Remove-Item -Force
        foreach ($excluded in @('opencv_videoio_ffmpeg*.dll', '_tkinter.pyd', 'tcl86t.dll', 'tk86t.dll')) {
            $found = Get-ChildItem -LiteralPath (Join-Path $bundlePath '_internal') -Recurse -File -Filter $excluded
            if ($found) { throw "Excluded native file is still in ${bundle}: $($found[0].FullName)" }
        }
        Copy-Item -LiteralPath LICENSE -Destination (Join-Path $bundlePath 'LICENSE')
        $catalogPath = Join-Path $bundlePath 'catalog'
        if (Test-Path -LiteralPath $catalogPath) { throw "Unexpected catalog folder in ${bundle}." }
        Copy-Item -LiteralPath $StarCatalog -Destination $catalogPath -Recurse
        & $Python packaging/write-windows-notices.py $bundlePath
        if ($LASTEXITCODE -ne 0) { throw "Could not collect notices for $bundle." }
    }
} finally {
    $env:Path = $previousPath
    $env:PYINSTALLER_CONFIG_DIR = $previousCache
    Pop-Location
}
