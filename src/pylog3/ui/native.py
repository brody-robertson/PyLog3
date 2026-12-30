# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""What Dear PyGui leaves to Windows: display scale, title bar, icon, the window's place and Save As."""

import ctypes
import os
import uuid
from ctypes import wintypes
from pathlib import Path

import dearpygui.dearpygui as dpg

from pylog3.ui import theme

SIZE, SMALLEST = (1280, 860), (526, 780)  # before display scaling. The smallest fits half a 1024 pixel wide screen.


def enable_dpi() -> float:
    """Ask Windows for sharp pixels and return the display scale."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return max(1.0, ctypes.windll.user32.GetDpiForSystem() / 96)
    except (AttributeError, OSError):
        return 1.0


def find_window(title: str) -> wintypes.HWND | None:
    """Our own window, not that of another copy of PyLog3."""
    user32 = ctypes.windll.user32
    user32.FindWindowExW.restype = wintypes.HWND
    user32.FindWindowExW.argtypes = (wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR)
    window, owner = None, wintypes.DWORD()
    while window := user32.FindWindowExW(None, window, None, title):
        user32.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(owner))
        if owner.value == os.getpid():
            return wintypes.HWND(window)
    return None


def style_window(window: wintypes.HWND) -> None:
    """Set the icon and match the Windows title bar to the app. Purely cosmetic, so failures are ignored."""
    try:
        user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.SendMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        # Title bar, then taskbar, each at its own size. Dear PyGui would load one size for both.
        for kind, metric in ((0, 49), (1, 11)):
            size = user32.GetSystemMetrics(metric)
            icon = user32.LoadImageW(None, str(theme.ICON_FILE), 1, size, size, 0x10)  # an icon, from a file
            if icon:
                user32.SendMessageW(window, 0x80, kind, icon)  # WM_SETICON
        # 20: dark mode (Windows 10 2004+). 35, 36: caption and text color (Windows 11).
        for attribute, value in ((20, 1), (35, _colorref(theme.BG)), (36, _colorref(theme.TEXT))):
            data = wintypes.DWORD(value)
            dwm.DwmSetWindowAttribute(window, attribute, ctypes.byref(data), 4)
    except (AttributeError, OSError):
        pass


def _colorref(rgb: tuple) -> int:
    return rgb[0] | rgb[1] << 8 | rgb[2] << 16


# ------------------------------------------------------------- remembered place
def opening_place(saved: list[int], scale: float) -> dict[str, int]:
    """create_viewport's arguments: the saved place, or centered if there is none to go back to."""
    area = wintypes.RECT()  # the main screen without its taskbar
    ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)  # SPI_GETWORKAREA
    room = area.right - area.left, area.bottom - area.top
    least = [min(round(n * scale), limit) for n, limit in zip(SMALLEST, room)]
    if _reachable(saved):
        x, y, width, height = saved
        width, height = max(width, least[0]), max(height, least[1])
    else:
        width, height = (min(round(n * scale), limit) for n, limit in zip(SIZE, room))
        x, y = area.left + (room[0] - width) // 2, area.top + (room[1] - height) // 2
    return {"x_pos": x, "y_pos": y, "width": width, "height": height, "min_width": least[0], "min_height": least[1]}


def _reachable(place: list[int]) -> bool:
    """Its title bar is on a connected screen, and it is no larger than all screens together."""
    if not place:
        return False
    user32 = ctypes.windll.user32
    user32.MonitorFromPoint.restype = wintypes.HMONITOR
    user32.MonitorFromPoint.argtypes = (wintypes.POINT, wintypes.DWORD)
    x, y, width, height = place
    borders = 20  # Windows counts a few invisible pixels on each side
    return (width <= user32.GetSystemMetrics(78) + borders and height <= user32.GetSystemMetrics(79) + borders
            and any(user32.MonitorFromPoint(wintypes.POINT(x + width * n // 10, y + 10), 0) for n in (1, 5, 9)))


def note_place(window: wintypes.HWND | None, settings) -> None:
    """A maximized window keeps the place it returns to; a minimized one changes nothing."""
    user32 = ctypes.windll.user32
    if not window or user32.IsIconic(window):
        return
    settings.maximized = bool(user32.IsZoomed(window))
    if not settings.maximized:
        # Dear PyGui's own position, because create_viewport shifts any other by the invisible border.
        settings.window = [*dpg.get_viewport_pos(), dpg.get_viewport_width(), dpg.get_viewport_height()]


def maximize(window: wintypes.HWND | None) -> None:
    ctypes.windll.user32.ShowWindow(window, 3)  # SW_MAXIMIZE


# --------------------------------------------------------------------- Save As
def _method(index: int, *types):
    """A COM method, by its place in the interface. If the call fails, it raises OSError."""
    return ctypes.WINFUNCTYPE(ctypes.HRESULT, *types)(index, "")


def ask_save(owner: wintypes.HWND | None, title: str, folder: str, name: str, label: str) -> Path | None:
    """Windows' own Save As window: the chosen file, or None if cancelled. label describes the type of file.

    It adds a missing suffix and asks before replacing a file. It waits for the user, so call it off the UI thread.
    """
    text, any_pointer, number = wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD
    dialog, start, choice, path = (any_pointer() for _ in range(4))
    save_dialog, its_interface, shell_item = (uuid.UUID(n).bytes_le for n in (
        "C0B4E2F3-BA21-4773-8DBA-335EC946EB8B", "84BCCD23-5FDE-4CDB-AEA4-AF64B83D78AB", "43826D1E-E718-42EE-BC55-A1E261C37BFE"))
    suffix = Path(name).suffix
    ctypes.oledll.ole32.CoInitializeEx(None, 2)  # single-threaded, as this window needs
    try:
        ctypes.oledll.ole32.CoCreateInstance(save_dialog, None, 1, its_interface, ctypes.byref(dialog))
        ctypes.oledll.shell32.SHCreateItemFromParsingName(text(folder), None, shell_item, ctypes.byref(start))
        _method(4, number, any_pointer)(dialog, 1, (text * 2)(label, f"*{suffix}"))  # SetFileTypes
        # Ask before replacing, only this type, keep the current folder, real files only, folder must exist, not read-only.
        _method(9, number)(dialog, 0x2 | 0x4 | 0x8 | 0x40 | 0x800 | 0x8000)  # SetOptions
        _method(12, any_pointer)(dialog, start)  # SetFolder
        _method(15, text)(dialog, name)  # SetFileName
        _method(17, text)(dialog, title)  # SetTitle
        _method(22, text)(dialog, suffix[1:])  # SetDefaultExtension
        _method(3, wintypes.HWND)(dialog, owner)  # Show, until the user is done
        _method(20, any_pointer)(dialog, ctypes.byref(choice))  # GetResult
        _method(5, number, any_pointer)(choice, 0x80058000, ctypes.byref(path))  # GetDisplayName: its full path
        return Path(ctypes.wstring_at(path.value))
    except OSError as exc:
        if exc.winerror == -2147023673:  # cancelled
            return None
        raise
    finally:
        ctypes.windll.ole32.CoTaskMemFree(path)
        for item in filter(None, (choice, start, dialog)):
            ctypes.WINFUNCTYPE(wintypes.ULONG)(2, "Release")(item)
        ctypes.windll.ole32.CoUninitialize()
