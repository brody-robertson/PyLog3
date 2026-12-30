# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""Additel 161 driver, written from the published ADT161 communication protocol.

Request:  "<address>:R:<command>" + 0x00
Reply:    "<address>:F:<command>:<data>" + 0x00   (E instead of F on error)

READ-ONLY BY DESIGN. The protocol also has write commands that change zero,
calibration, address and baud rate. This driver cannot build one.

Not in the document, but seen on a real module (firmware DPS-EX V00.00.00.13):
- it runs at 4800 baud and ignores requests sent with one stop bit;
- MRMD replies carry the unit: "1:F:MRMD:     1.5:PSI";
- the first request after traffic at a wrong baud rate gets no answer.
"""

import math
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal

import serial

from pylog3.core import units
from pylog3.core.models import Identity
from pylog3.drivers.base import LinkError, ProtocolError, ReadTimeout

EOS = b"\x00"
READ_PRESSURE = "MRMD"
READ_COMMANDS = frozenset({READ_PRESSURE, "OCODE", "OVER", "ORAN", "OSENS"})
BAUD_RATES = (4800, 9600, 19200, 38400, 115200)
# Two stop bits also suit a device that expects one: it just sees a longer pause.
STOP_BITS = serial.STOPBITS_TWO
MAX_REPLY = 256
SENSOR_TYPES = {"A": "absolute", "D": "differential", "G": "gauge"}


@dataclass(frozen=True)
class ProtocolConfig:
    port: str
    baud: int = 4800
    address: int = 1
    timeout: float = 0.5
    retries: int = 1


def build_request(address: int, command: str) -> bytes:
    if command not in READ_COMMANDS:
        raise ValueError(f"{command!r} is not an allowed read command")
    if not 1 <= address <= 127:
        raise ValueError("address must be 1-127")
    return f"{address:03d}:R:{command}".encode("ascii") + EOS


def parse_reply(frame: bytes, address: int, command: str) -> list[str]:
    """Validate a complete reply and return its data fields."""
    if not frame.endswith(EOS):
        raise ReadTimeout("no reply" if not frame else "incomplete reply")
    try:
        fields = [f.strip() for f in frame[:-1].decode("ascii").split(":")]
    except UnicodeDecodeError:
        raise ProtocolError("reply is not ASCII (wrong baud rate?)") from None
    if len(fields) < 3:
        raise ProtocolError(f"malformed reply {frame!r}")
    if not fields[0].isdigit() or int(fields[0]) != address:
        raise ProtocolError(f"reply from unexpected address {fields[0]!r}")
    if fields[1] == "E":
        raise ProtocolError("device error: " + ":".join(fields[2:]))
    if fields[1] != "F" or fields[2] != command:
        raise ProtocolError(f"unexpected reply {frame!r}")
    return fields[3:]


def parse_reading(fields: list[str]) -> tuple[float, float, str]:
    """MRMD data -> value, its last decimal place (0.1 for 500.1) and its unit ("" if none is sent)."""
    try:
        value = float(fields[0])
    except (IndexError, ValueError):
        raise ProtocolError(f"no numeric pressure in {fields!r}") from None
    if not math.isfinite(value):
        raise ProtocolError("non-finite pressure")
    name = fields[1] if len(fields) > 1 else ""
    unit = units.lookup(name)
    if name and unit is None:
        raise ProtocolError(f"the module is set to an unsupported unit: {name}")
    return value, 10.0 ** Decimal(fields[0]).as_tuple().exponent, unit or ""


def parse_range(fields: list[str]) -> tuple[str, float | None]:
    """["0.0000PSI", "30000.0000PSI", ...] -> "0 to 30,000 PSI" and the maximum in PSI, if known."""
    ends = [re.fullmatch(r"(-?\d+\.?\d*)\s*(\D*)", f) for f in fields[:2]]
    if len(ends) < 2 or not all(ends):
        return ":".join(fields), None
    low, high = (float(m[1]) for m in ends)
    unit = units.lookup(ends[1][2])
    return f"{low:,.10g} to {high:,.10g} {ends[1][2]}".strip(), units.to_psi(high, unit) if unit else None


class Additel161:
    def __init__(self, config: ProtocolConfig, device_unit: str, serial_factory=serial.Serial):
        self.config = config
        self.device_unit = device_unit
        self.source = f"ADT161@{config.port}"
        self.step = 0.1
        self._factory = serial_factory
        self._port = None

    def open(self) -> None:
        c = self.config
        try:
            self._port = self._factory(
                port=c.port, baudrate=c.baud, stopbits=STOP_BITS, timeout=c.timeout, write_timeout=c.timeout
            )
        except (serial.SerialException, OSError) as exc:
            text = str(exc)
            if "PermissionError" in text or "Access is denied" in text:
                text = f"{c.port} is in use by another program, or access was denied"
            elif "FileNotFoundError" in text:
                text = f"{c.port} was not found"
            raise LinkError(text) from exc

    def close(self) -> None:
        port, self._port = self._port, None
        if port is not None:
            try:
                port.close()
            except (serial.SerialException, OSError):
                pass  # already unplugged

    def _query(self, command: str) -> list[str]:
        if self._port is None:
            raise LinkError("port is not open")
        request = build_request(self.config.address, command)
        for attempt in range(self.config.retries + 1):
            try:
                self._port.reset_input_buffer()
                self._port.write(request)
                frame = self._port.read_until(EOS, MAX_REPLY)
            except (serial.SerialException, OSError) as exc:
                raise LinkError(f"lost {self.config.port}: {exc}") from exc
            try:
                return parse_reply(frame, self.config.address, command)
            except (ReadTimeout, ProtocolError):
                if attempt == self.config.retries:
                    raise
        raise AssertionError("unreachable")

    def identify(self) -> Identity:
        # The serial number proves an ADT161 is answering; the rest is extra.
        number = ":".join(self._query("OCODE"))
        extra = {}
        for command in ("OVER", "ORAN", "OSENS"):
            try:
                extra[command] = self._query(command)
            except (ReadTimeout, ProtocolError):
                extra[command] = []
        unit = parse_reading(self._query(READ_PRESSURE))[2]
        self.device_unit = unit or self.device_unit
        self.source = f"ADT161 SN {number}"
        kind = ":".join(extra["OSENS"])
        text, maximum = parse_range(extra["ORAN"])
        return Identity("Additel 161", number, ":".join(extra["OVER"]), text, SENSOR_TYPES.get(kind, kind), unit,
                        maximum=maximum)

    def read_psi(self) -> float:
        value, step, unit = parse_reading(self._query(READ_PRESSURE))
        self.step = units.to_psi(step, unit or self.device_unit)
        return units.to_psi(value, unit or self.device_unit)


@dataclass(frozen=True)
class Module:
    """A transducer that answered a scan."""

    port: str
    baud: int
    serial: str

    @property
    def label(self) -> str:
        return f"Additel 161   SN {self.serial}   ({self.port})"


def find_module(port: str, address: int, bauds=BAUD_RATES, serial_factory=serial.Serial) -> Module | None:
    """Ask for a serial number at each baud rate. LinkError if the port won't open."""
    for baud in bauds:
        # One retry: the first request after a wrong baud rate is lost.
        driver = Additel161(ProtocolConfig(port, baud, address, 0.3, 1), "PSI", serial_factory)
        try:
            driver.open()
            return Module(port, baud, ":".join(driver._query("OCODE")))
        except (ReadTimeout, ProtocolError):
            continue
        finally:
            driver.close()
    return None


def scan_modules(ports, address: int, bauds=BAUD_RATES, serial_factory=serial.Serial) -> tuple[list[Module], list[str]]:
    """Check ports (from pyserial's comports()) at once.

    Returns the modules found and the reasons any port could not be checked.
    """
    # Opening a Bluetooth port can hang for a long time, and modules use USB.
    names = [p.device for p in ports if "BTHENUM" not in (p.hwid or "")]
    found, problems = [], []

    def check(name: str) -> None:
        try:
            module = find_module(name, address, bauds, serial_factory)
            if module:
                found.append(module)
        except LinkError as exc:
            problems.append(str(exc))

    if names:
        with ThreadPoolExecutor(len(names)) as pool:
            list(pool.map(check, names))
    return sorted(found, key=lambda m: m.serial), sorted(problems)
