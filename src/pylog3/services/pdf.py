# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""Just enough PDF for a one-page report: text, lines, boxes and curves.

Uses the standard Helvetica fonts every PDF viewer has, so nothing is embedded.
Coordinates are points (1/72 inch) from the bottom left. Colours are "#rrggbb".
"""

import zlib

LETTER = (612, 792)
# Helvetica widths for characters 32 to 126, in 1/1000 of the font size.
_WIDTHS = [int(w) for w in """
278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 278 278 584
584 584 556 1015 667 667 722 722 667 611 778 722 278 500 667 556 833 722 778 667 778 722 667 611 722 667 944 667 667
611 278 278 278 469 556 333 556 556 500 556 556 278 556 556 222 222 500 222 833 556 556 556 556 333 500 278 556 500
722 500 500 500 334 260 334 584""".split()]


def text_width(text: str, size: float, bold: bool = False) -> float:
    total = sum(_WIDTHS[ord(c) - 32] if 32 <= ord(c) < 127 else 600 for c in text)
    return total * size / 1000 * (1.08 if bold else 1)  # bold is slightly wider


def fit(text: str, size: float, width: float, bold: bool = False) -> str:
    """Shorten text with dots if it is too wide."""
    if text_width(text, size, bold) <= width:
        return text
    while text and text_width(text + "...", size, bold) > width:
        text = text[:-1]
    return text.rstrip() + "..."


def wrap(text: str, size: float, width: float, max_lines: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        longer = f"{line} {word}".strip()
        if line and text_width(longer, size) > width:
            lines.append(line)
            line = word
        else:
            line = longer
    lines.append(line)
    if len(lines) > max_lines:
        lines = [*lines[: max_lines - 1], " ".join(lines[max_lines - 1 :])]
    return [fit(x, size, width) for x in lines]


def _rgb(color: str) -> str:
    return " ".join(f"{int(color[i : i + 2], 16) / 255:.3f}" for i in (1, 3, 5))


class Page:
    def __init__(self, size: tuple[int, int] = LETTER):
        self.width, self.height = size
        self._ops: list[str] = ["1 J 1 j"]  # round line ends and joins

    def text(self, x, y, text: str, size=9.0, color="#0b0b0b", bold=False, align="left") -> None:
        if align != "left":
            x -= text_width(text, size, bold) * (0.5 if align == "center" else 1)
        # Characters outside the standard Western set print as "?".
        safe = text.encode("cp1252", "replace").decode("latin-1")
        safe = "".join(c if ord(c) >= 32 else " " for c in safe)
        safe = safe.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        self._ops.append(f"BT {_rgb(color)} rg /F{2 if bold else 1} {size} Tf {x:.2f} {y:.2f} Td ({safe}) Tj ET")

    def line(self, x1, y1, x2, y2, color="#e1e0d9", width=0.5, dash: str = "") -> None:
        self._ops.append(f"q {_rgb(color)} RG {width} w [{dash}] 0 d {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S Q")

    def box(self, x, y, w, h, color: str) -> None:
        self._ops.append(f"{_rgb(color)} rg {x:.2f} {y:.2f} {w:.2f} {h:.2f} re f")

    def curve(self, points: list[tuple[float, float]], color: str, width=1.5) -> None:
        if len(points) == 1:
            self.dot(*points[0], color, width / 2)
        elif points:
            path = " l ".join(f"{x:.2f} {y:.2f}" for x, y in points[1:])
            self._ops.append(f"{_rgb(color)} RG {width} w {points[0][0]:.2f} {points[0][1]:.2f} m {path} l S")

    def dot(self, x, y, color: str, radius=3.0) -> None:
        # A zero-length line with round ends is a filled circle.
        self.line(x, y, x, y, color, radius * 2)

    def to_bytes(self, title: str) -> bytes:
        content = zlib.compress("\n".join(self._ops).encode("latin-1"))
        font = "<< /Type /Font /Subtype /Type1 /BaseFont /{} /Encoding /WinAnsiEncoding >>"
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.width} {self.height}] /Contents 4 0 R "
            "/Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>".encode(),
            f"<< /Length {len(content)} /Filter /FlateDecode >>\nstream\n".encode() + content + b"\nendstream",
            font.format("Helvetica").encode(),
            font.format("Helvetica-Bold").encode(),
            f"<< /Title <FEFF{title.encode('utf-16-be').hex()}> /Producer (PyLog3) >>".encode(),
        ]
        out, offsets = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
        for number, body in enumerate(objects, 1):
            offsets.append(len(out))
            out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
        start = len(out)
        out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
        out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
        out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info 7 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
        return bytes(out)
