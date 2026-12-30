# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
import os
from pathlib import Path

import dearpygui.dearpygui as dpg

BG, PANEL, FIELD = (18, 22, 29), (26, 32, 41), (38, 46, 58)
BORDER, HOVER = (54, 65, 81), (56, 70, 88)
TEXT, MUTED, DISABLED = (222, 229, 238), (142, 155, 173), (92, 103, 119)
CYAN, GREEN, AMBER, RED, GRAY = (45, 212, 232), (52, 199, 120), (245, 170, 50), (239, 83, 80), (110, 120, 135)
YELLOW = (255, 221, 51)

ASSETS = Path(__file__).parent.parent / "assets"
FONT_FILE = ASSETS / "fonts" / "CascadiaMono.ttf"
ICON_FILE = ASSETS / "icon.ico"  # made from docs/icon.svg
BIG_FONTS = ("font_50", "font_44", "font_38", "font_32")  # for the current pressure: the largest that fits
LEAST_HALF = 240  # narrowest left or right half of the window, before display scaling. Everything still fits.


def load_fonts(scale: float) -> None:
    """Segoe UI comes from Windows; the digits use the bundled monospace font."""
    segoe = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "segoeui.ttf"
    ui = segoe if segoe.exists() else FONT_FILE
    with dpg.font_registry():
        dpg.add_font(str(ui), round(17 * scale), tag="font_ui")
        dpg.add_font(str(FONT_FILE), round(15 * scale), tag="font_mono")
        for tag in BIG_FONTS:
            dpg.add_font(str(FONT_FILE), round(int(tag[-2:]) * scale), tag=tag)
    dpg.bind_font("font_ui")


def _button_theme(tag: str, color: tuple, text=(12, 16, 22), enabled=True) -> None:
    light = tuple(min(255, c + 22) for c in color)
    with dpg.theme(tag=tag), dpg.theme_component(dpg.mvButton, enabled_state=enabled):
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
        dpg.mvThemeCol_SeparatorHovered: CYAN, dpg.mvThemeCol_SeparatorActive: CYAN,  # column edges being dragged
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
            dpg.add_theme_style(dpg.mvStyleVar_SelectableTextAlign, 0, 0.5)  # level with the other texts of a table row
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
    # An alert flashes between these. It is a disabled button, so it ignores the mouse.
    _button_theme("alarm_on", RED, enabled=False)
    _button_theme("alarm_off", (66, 26, 30), RED, enabled=False)
    # The left and right halves of the window are two table columns. Dear PyGui takes their least width
    # from the frame padding, so the halves themselves need the normal padding back.
    for tag, frame, cell in (("layout", (LEAST_HALF, 0), (4, 0)), ("half", (8, 5), (4, 2))):
        with dpg.theme(tag=f"theme_{tag}"), dpg.theme_component(dpg.mvAll):
            dpg.add_theme_style(dpg.mvStyleVar_FramePadding, *(round(v * scale) for v in frame))
            dpg.add_theme_style(dpg.mvStyleVar_CellPadding, *(round(v * scale) for v in cell))
    with dpg.theme(tag="theme_trace"), dpg.theme_component(dpg.mvLineSeries):
        dpg.add_theme_color(dpg.mvPlotCol_Line, CYAN, category=dpg.mvThemeCat_Plots)
        dpg.add_theme_style(dpg.mvPlotStyleVar_LineWeight, 1.8 * scale, category=dpg.mvThemeCat_Plots)
