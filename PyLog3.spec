# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
# Build with scripts/build.ps1
from pathlib import Path

root = Path(SPECPATH)
a = Analysis(
    [str(root / "src/pylog3/__main__.py")],
    pathex=[str(root / "src")],
    datas=[(str(root / "src/pylog3/assets"), "pylog3/assets")],
    excludes=["tkinter", "numpy", "PIL", "lxml", "pytest", "setuptools"],
)
exe = EXE(
    PYZ(a.pure), a.scripts, a.binaries, a.datas,
    name="PyLog3", icon=str(root / "src/pylog3/assets/icon.ico"), console=False, upx=False,
)
