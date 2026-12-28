# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
# Tests, builds dist\PyLog3.exe, self-tests it, then zips it for a GitHub release.
param([switch]$SkipTests)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root '.venv\Scripts\python.exe'
$work = Join-Path $env:TEMP 'pylog3-build'      # scratch files stay out of OneDrive
Push-Location $root
try {
    if (-not $SkipTests) {
        & $python -m pytest -q
        if ($LASTEXITCODE) { throw 'Tests failed' }
    }
    & $python -m PyInstaller --noconfirm --log-level WARN --workpath $work --distpath (Join-Path $root 'dist') PyLog3.spec
    if ($LASTEXITCODE) { throw 'Build failed' }
    $check = Join-Path $work ('selftest-' + (Get-Date -Format yyyyMMdd-HHmmss))
    $p = Start-Process (Join-Path $root 'dist\PyLog3.exe') -ArgumentList '--self-test', "`"$check`"" -PassThru
    $null = $p.Handle                            # needed for ExitCode
    if (-not $p.WaitForExit(90000)) { $p.Kill(); throw 'Self-test timed out' }
    if ($p.ExitCode) { throw "Self-test failed, see $check" }
    # Only these files go in the zip, never PyLog3.db.
    $version = & $python -c "import sys; sys.path.insert(0, 'src'); import pylog3; print(pylog3.__version__)"
    $zip = Join-Path $root "dist\PyLog3-$version-windows-x64.zip"
    Compress-Archive -Force -DestinationPath $zip -Path 'dist\PyLog3.exe', 'LICENSE', 'THIRD_PARTY_NOTICES.txt'
    Write-Output "OK: dist\PyLog3.exe (self-test results in $check)"
    Write-Output "OK: $zip"
    Write-Output "SHA-256: $((Get-FileHash $zip -Algorithm SHA256).Hash)"
} finally { Pop-Location }
