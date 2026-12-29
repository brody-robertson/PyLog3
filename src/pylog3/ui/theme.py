# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
import ctypes
import os
from ctypes import wintypes
from pathlib import Path

import dearpygui.dearpygui as dpg

BG, PANEL, FIELD = (18, 22, 29), (26, 32, 41), (38, 46, 58)
BORDER, HOVER = (54, 65, 81), (56, 70, 88)
TEXT, MUTED, DISABLED = (222, 229, 238), (142, 155, 173), (92, 103, 119)
CYAN, GREEN, AMBER, RED, GRAY = (45, 212, 232), (52, 199, 120), (245, 170, 50), (239, 83, 80), (110, 120, 135)

ASSETS = Path(__file__).parent.parent / "assets"
FONT_FILE = ASSETS / "fonts" / "CascadiaMono.ttf"
ICON_FILE = ASSETS / "icon.ico"  # made from docs/icon.svg


def enable_dpi() -> float:
    """Ask Windows for sharp pixels and return the display scale."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return max(1.0, ctypes.windll.user32.GetDpiForSystem() / 96)
    except (AttributeError, OSError):
        return 1.0


def style_window(title: str) -> None:
    """Set the icon and match the Windows title bar to the app. Purely cosmetic, so failures are ignored."""
    try:
        user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
        user32.FindWindowExW.restype = wintypes.HWND
        user32.FindWindowExW.argtypes = (wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR)
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.SendMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        window, owner = None, wintypes.DWORD()
        while window := user32.FindWindowExW(None, window, None, title):
            user32.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(owner))
            if owner.value != os.getpid():
                continue  # another copy of PyLog3
            # Title bar, then taskbar, each at its own size. Dear PyGui would load one size for both.
            for kind, metric in ((0, 49), (1, 11)):
                size = user32.GetSystemMetrics(metric)
                icon = user32.LoadImageW(None, str(ICON_FILE), 1, size, size, 0x10)  # an icon, from a file
                if icon:
                    user32.SendMessageW(window, 0x80, kind, icon)  # WM_SETICON
            # 20: dark mode (Windows 10 2004+). 35, 36: caption and text color (Windows 11).
            for attribute, value in ((20, 1), (35, _colorref(BG)), (36, _colorref(TEXT))):
                data = wintypes.DWORD(value)
                dwm.DwmSetWindowAttribute(wintypes.HWND(window), attribute, ctypes.byref(data), 4)
    except (AttributeError, OSError):
        pass


def _colorref(rgb: tuple) -> int:
    return rgb[0] | rgb[1] << 8 | rgb[2] << 16


def load_fonts(scale: float) -> None:
    """Segoe UI comes from Windows; the digits use the bundled monospace font."""
    segoe = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "segoeui.ttf"
    ui = segoe if segoe.exists() else FONT_FILE
    with dpg.font_registry():
        dpg.add_font(str(ui), round(17 * scale), tag="font_ui")
        dpg.add_font(str(FONT_FILE), round(15 * scale), tag="font_mono")
        dpg.add_font(str(FONT_FILE), round(50 * scale), tag="font_big")
    dpg.bind_font("font_ui")


def _button_theme(tag: str, color: tuple, text=(12, 16, 22)) -> None:
    light = tuple(min(255, c + 22) for c in color)
    with dpg.theme(tag=tag), dpg.theme_component(dpg.mvButton):
        dpg.add_theme_color(dpg.mvThemeCol_Button, color)
        dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, light)
        dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, color)
        dpg.add_theme_color(dpg.mvThemeCol_Text, text)


def build_themes(scale: float) -> None:
    colors = {
        dpg.mvThemeCol_WindowBg: BG, dpg.mvThemeCol_ChildBg: PANEL, dpg.mvThemeCol_PopupBg: PANEL,
        dpg.mvThemeCol_Border: BORDER, dpg.mvThemeCol_FrameBg: FIELD,
        dpg.mvThemeCol_FrameBgHovered: HOVER, dpg.mvThemeCol_FrameBgActive: HOVER,
        dpg.mvThemeCol_TitleBg: PANEL, dpg.mvThemeCol_TitleBgActive: FIELD,
        dpg.mvThemeCol_Button: FIELD, dpg.mvThemeCol_ButtonHovered: HOVER,
        dpg.mvThemeCol_ButtonActive: BORDER, dpg.mvThemeCol_Header: (24, 92, 108),
        dpg.mvThemeCol_HeaderHovered: HOVER, dpg.mvThemeCol_HeaderActive: HOVER,
        dpg.mvThemeCol_Tab: PANEL, dpg.mvThemeCol_TabHovered: HOVER, dpg.mvThemeCol_TabActive: FIELD,
        dpg.mvThemeCol_CheckMark: CYAN, dpg.mvThemeCol_Text: TEXT, dpg.mvThemeCol_Separator: BORDER,
        dpg.mvThemeCol_TableHeaderBg: FIELD, dpg.mvThemeCol_TableBorderLight: BORDER,
        dpg.mvThemeCol_ScrollbarBg: PANEL, dpg.mvThemeCol_ScrollbarGrab: BORDER,
    }
    styles = {
        dpg.mvStyleVar_FrameRounding: (4,), dpg.mvStyleVar_ChildRounding: (6,),
        dpg.mvStyleVar_FramePadding: (8, 5), dpg.mvStyleVar_ItemSpacing: (8, 7),
        dpg.mvStyleVar_WindowPadding: (10, 9), dpg.mvStyleVar_ChildBorderSize: (1,),
    }
    with dpg.theme(tag="theme_app"):
        with dpg.theme_component(dpg.mvAll):
            for key, value in colors.items():
                dpg.add_theme_color(key, value)
            for key, value in styles.items():
                dpg.add_theme_style(key, *(round(v * scale) for v in value))
        for kind in (dpg.mvButton, dpg.mvCombo, dpg.mvInputText, dpg.mvInputInt, dpg.mvInputFloat, dpg.mvCheckbox):
            with dpg.theme_component(kind, enabled_state=False):
                dpg.add_theme_color(dpg.mvThemeCol_Text, DISABLED)
                for key in (
                    dpg.mvThemeCol_Button, dpg.mvThemeCol_ButtonHovered, dpg.mvThemeCol_ButtonActive,
                    dpg.mvThemeCol_FrameBg, dpg.mvThemeCol_FrameBgHovered, dpg.mvThemeCol_FrameBgActive,
                ):
                    dpg.add_theme_color(key, (31, 37, 47))
    dpg.bind_theme("theme_app")
    for name, color in (("green", GREEN), ("amber", AMBER), ("red", RED), ("cyan", CYAN)):
        _button_theme(f"button_{name}", color)
    _button_theme("button_gray", (74, 85, 101), TEXT)
    with dpg.theme(tag="theme_trace"), dpg.theme_component(dpg.mvLineSeries):
        dpg.add_theme_color(dpg.mvPlotCol_Line, CYAN, category=dpg.mvThemeCat_Plots)
        dpg.add_theme_style(dpg.mvPlotStyleVar_LineWeight, 1.8 * scale, category=dpg.mvThemeCat_Plots)
