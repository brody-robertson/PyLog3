# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""Export one calibration event from the database to CSV, XLSX or a PDF report."""

import csv
import os
import re
from pathlib import Path

from openpyxl import Workbook

from pylog3.services.logger import COLUMNS, format_row
from pylog3.services.report import write_report
from pylog3.services.store import Store

NUMERIC = {"cal_event", "elapsed_s", "pressure", "raw_psi", "tare_psi"}
SHEET_ROWS = 1_000_000  # Excel's limit is 1,048,576


def export_name(event) -> str:
    """Default file name, without a suffix."""
    name = re.sub(r"[^\w\-]+", "_", event["name"]).strip("_")[:60]
    stamp = event["started"][:19].replace("-", "").replace(":", "").replace("T", "_")
    return "_".join(filter(None, (f"CalEvent{event['id']:04d}", name, stamp)))


def unique_path(path: Path) -> Path:
    n, candidate = 2, path
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}_{n}{path.suffix}")
        n += 1
    return candidate


def export(store: Store, event_id: int, target: Path) -> Path:
    """Returns the path written; an existing file is never overwritten."""
    event = store.event(event_id)
    step = store.step(event)
    rows = (format_row(event["name"], r, step) for r in store.samples(event_id, event["row_count"]))
    target = unique_path(target)
    partial = target.with_name(target.name + ".partial")
    try:
        if target.suffix.lower() == ".pdf":
            write_report(store, event, step, partial)
        elif target.suffix.lower() == ".xlsx":
            _to_xlsx(event, rows, partial)
        else:
            with partial.open("w", newline="", encoding="utf-8") as out:
                writer = csv.writer(out)
                writer.writerow(COLUMNS)
                writer.writerows(rows)
        os.rename(partial, target)
    finally:
        partial.unlink(missing_ok=True)
    return target


def _to_xlsx(event, rows, target: Path) -> None:
    book = Workbook(write_only=True)
    details = book.create_sheet("Cal Event")
    details.column_dimensions["A"].width, details.column_dimensions["B"].width = 20, 60
    for label, value in (
        ("Cal event", event["id"]), ("Test name", event["name"]), ("Operator", event["operator"]),
        ("Notes", event["notes"]), ("Started", event["started"]), ("Last reading", event["last_reading"]),
        ("Rows", event["row_count"]), ("Instrument", event["model"]), ("Serial number", event["serial"]),
        ("Firmware", event["firmware"]), ("Range", event["range"]), ("Sensor type", event["sensor_type"]),
        ("Device unit", event["device_unit"]), ("Simulated data", "YES" if event["simulated"] else "no"),
        ("Pressure", "raw_psi - tare_psi, converted to unit (inH2O at 4 C)"),
        ("PyLog3 version", event["app_version"]),
    ):
        details.append([label, _text(value) if isinstance(value, str) else value])
    numeric = [name in NUMERIC for name in COLUMNS]
    sheet, used = _data_sheet(book, 1), 0
    for row in rows:
        if used >= SHEET_ROWS:
            sheet, used = _data_sheet(book, len(book.worksheets)), 0
        sheet.append([(float(v) if v else None) if num else _text(v) for v, num in zip(row, numeric)])
        used += 1
    with target.open("wb") as out:
        book.save(out)


def _data_sheet(book: Workbook, number: int):
    sheet = book.create_sheet(f"Data {number}")
    sheet.freeze_panes = "A2"
    for column, width in zip("ABCDEFGHIJ", (10, 31, 11, 16, 8, 16, 14, 24, 22, 24)):
        sheet.column_dimensions[column].width = width
    sheet.append(COLUMNS)
    return sheet


def _text(value: str) -> str:
    # Text typed by the user must never become a formula.
    return "'" + value if value.startswith("=") else value
