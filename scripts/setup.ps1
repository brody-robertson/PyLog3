# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
# Creates .venv and installs the exact locked versions.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { python -m venv (Join-Path $root '.venv') }
& $python -m pip install --disable-pip-version-check -r (Join-Path $root 'requirements.lock')
if ($LASTEXITCODE) { throw 'Dependency install failed' }
& $python -m pip install --disable-pip-version-check --no-deps --no-build-isolation -e $root
if ($LASTEXITCODE) { throw 'PyLog3 install failed' }
