# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
import ctypes
import json
import logging
import os
import sys
import uuid
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from pylog3.core.units import UNITS
from pylog3.drivers.additel161 import BAUD_RATES

log = logging.getLogger(__name__)
APP_DIR = Path(os.environ.get("APPDATA", Path.home())) / "PyLog3"


def database_path() -> Path:
    """Beside PyLog3.exe, so the two travel together. From source: the project folder."""
    frozen = getattr(sys, "frozen", False)
    folder = Path(sys.executable).parent if frozen else Path(__file__).resolve().parents[2]
    return folder / "PyLog3.db"


def documents_folder() -> Path:
    """The real Documents folder, which may be redirected (e.g. to OneDrive)."""
    try:
        folder_id = uuid.UUID("FDD39AD0-238F-46AF-ADB4-6C85480369C7").bytes_le
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(folder_id, 0, None, ctypes.byref(out)) == 0:
            path = Path(out.value)
            ctypes.windll.ole32.CoTaskMemFree(out)
            return path
    except (AttributeError, OSError):
        pass
    return Path.home() / "Documents"


@dataclass
class Settings:
    port: str = ""
    scan_baud: str = "Auto"  # or one rate, to scan only that
    address: int = 1
    timeout: float = 0.5
    retries: int = 1
    interval: float = 0.1
    unit: str = "PSI"
    device_unit: str = "kPa"
    simulate: bool = True
    faults: bool = False
    slope_window: float = 2.0
    operator: str = ""
    export_folder: str = ""
    # serial number -> unit the user confirmed against a reference
    confirmed_units: dict = field(default_factory=dict)
    window: list = field(default_factory=list)  # left, top, width and height in pixels
    maximized: bool = False
    columns: dict = field(default_factory=dict)  # table -> column widths, if the user changed them

    def __post_init__(self):
        self.export_folder = self.export_folder or str(documents_folder() / "PyLog3")
        self.interval = min(max(float(self.interval), 0.1), 10.0)
        self.timeout = min(max(float(self.timeout), 0.05), 5.0)
        self.slope_window = min(max(float(self.slope_window), 0.5), 60.0)
        self.retries = min(max(int(self.retries), 0), 5)
        self.address = min(max(int(self.address), 1), 127)
        self.scan_baud = self.scan_baud if self.scan_baud in map(str, BAUD_RATES) else "Auto"
        self.unit = self.unit if self.unit in UNITS else "PSI"
        self.device_unit = self.device_unit if self.device_unit in UNITS else "kPa"
        for name in ("confirmed_units", "columns"):
            if not isinstance(getattr(self, name), dict):
                setattr(self, name, {})
        if not (isinstance(self.window, list) and [type(n) for n in self.window] == [int] * 4):
            self.window = []

    @classmethod
    def load(cls, path: Path) -> "Settings":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            known = {f.name for f in fields(cls)}
            return cls(**{k: v for k, v in data.items() if k in known})
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError):
            log.warning("ignoring unreadable settings", exc_info=True)
        return cls()

    def save(self, path: Path) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
            os.replace(temp, path)
        except OSError:
            log.warning("could not save settings", exc_info=True)
