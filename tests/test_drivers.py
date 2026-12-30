# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
from types import SimpleNamespace

import pytest
import serial

from pylog3.core.models import UNDERPRESSURE
from pylog3.drivers import additel161 as a
from pylog3.drivers.base import LinkError, ProtocolError, ReadTimeout
from pylog3.drivers.simulator import CYCLE, Simulator, profile_pressure


class FakeSerial:
    """Answers like the documented protocol."""

    def __init__(self, replies, good_baud=4800, **kw):
        self.replies, self.ok = replies, (kw["baudrate"], kw["stopbits"]) == (good_baud, 2)
        self.sent, self.closed, self.last = [], False, b""

    def reset_input_buffer(self): pass

    def write(self, data):
        self.sent.append(data)
        self.last = data

    def read_until(self, eos, size):
        if not self.ok:
            return b"\xff\x00"
        reply = self.replies.get(self.last, b"")
        if isinstance(reply, list):
            reply = reply.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def close(self): self.closed = True


BASE = {
    b"001:R:OCODE\0": b"001:F:OCODE:12345\0",
    b"001:R:OSENS\0": b"001:F:OSENS:G\0",
    b"001:R:MRMD\0": b"001:F:MRMD:1000.0\0",
}


# Captured from an ADT161, with the serial number replaced.
REAL = {
    b"001:R:OCODE\0": b"1:F:OCODE:DPSE000X00000\0",
    b"001:R:OVER\0": b"1:F:OVER:DPS-EX V00.00.00.13\0",
    b"001:R:ORAN\0": b"1:F:ORAN:     0.0000PSI: 30000.0000PSI:G: 3\0",
    b"001:R:OSENS\0": b"1:F:OSENS:G\0",
    b"001:R:MRMD\0": b"1:F:MRMD:     1.5:PSI\0",
}


def make(replies=BASE, unit="kPa", retries=0):
    d = a.Additel161(a.ProtocolConfig("COM9", retries=retries), unit,
                     lambda **kw: FakeSerial(replies, **kw))
    d.open()
    return d


def test_request_is_nul_terminated():
    assert a.build_request(1, "MRMD") == b"001:R:MRMD\x00"


@pytest.mark.parametrize("cmd", ["OZERO", "MZERO", "OCS", "OCP", "OCPOK", "OBAUD", "OADD", "ABSZ", "MRMD:W"])
def test_write_commands_cannot_be_built(cmd):
    with pytest.raises(ValueError):
        a.build_request(1, cmd)


def test_every_allowed_command_is_a_read():
    for cmd in a.READ_COMMANDS:
        assert a.build_request(5, cmd).split(b":")[1] == b"R"


def test_read_and_identify():
    d = make()
    ident = d.identify()
    assert (ident.serial, ident.sensor_type, ident.firmware) == ("12345", "gauge", "")
    assert ident.unit == "" and d.read_psi() == pytest.approx(145.0377, rel=1e-5)
    d.device_unit = "PSI"
    assert d.read_psi() == 1000.0


def test_replies_captured_from_a_real_module():
    d = make(REAL)
    ident = d.identify()
    assert ident.serial == "DPSE000X00000" and ident.firmware == "DPS-EX V00.00.00.13"
    assert (ident.range, ident.sensor_type, ident.unit) == ("0 to 30,000 PSI", "gauge", "PSI")
    assert d.device_unit == "PSI" and d.read_psi() == 1.5  # not the kPa default
    assert ident.maximum == 30_000 and d.step == 0.1


def test_unit_change_on_the_module_is_followed():
    d = make({**REAL, b"001:R:MRMD\0": b"1:F:MRMD: 1.0:MPA\0"})
    assert d.read_psi() == pytest.approx(145.0377, rel=1e-5)
    assert d.step == pytest.approx(14.50377, rel=1e-5)


@pytest.mark.parametrize("text,step", [("500.1", 0.1), ("500.12", 0.01), ("500", 1), ("-0.0", 0.1), ("5.0E+2", 10)])
def test_step_is_the_last_decimal_place_sent(text, step):
    d = make({b"001:R:MRMD\0": f"1:F:MRMD:{text:>8}:PSI\0".encode()})
    assert d.read_psi() == float(text) and d.step == pytest.approx(step)


@pytest.mark.parametrize("fields,text,maximum", [
    (["0.0000PSI", "30000.0000PSI", "G", "3"], "0 to 30,000 PSI", 30_000),
    (["-0.1MPA", "2.5MPA"], "-0.1 to 2.5 MPA", pytest.approx(362.594, abs=0.001)),
    (["0", "100"], "0 to 100", None), (["0.0FURLONG", "1.0FURLONG"], "0 to 1 FURLONG", None), ([], "", None), (["1.2.3PSI", "x"], "1.2.3PSI:x", None),
])
def test_range_and_maximum(fields, text, maximum):
    assert a.parse_range(fields) == (text, maximum)


@pytest.mark.parametrize("frame,error", [
    (b"", ReadTimeout), (b"001:F:MRMD:12", ReadTimeout),
    (b"001:E:MRMD:1007\0", ProtocolError), (b"002:F:MRMD:1\0", ProtocolError),
    (b"001:F:OVER:1\0", ProtocolError), (b"001:F:MRMD:nan\0", ProtocolError),
    (b"001:F:MRMD:abc\0", ProtocolError), (b"001:F:MRMD\0", ProtocolError),
    (b"\xff\xfe\0", ProtocolError), (b"\0", ProtocolError),
    (b"001:F:MRMD:5:FURLONGS\0", ProtocolError),
])
def test_bad_replies(frame, error):
    with pytest.raises(error):
        make({b"001:R:MRMD\0": frame}).read_psi()


def test_retry_then_success():
    d = make({b"001:R:MRMD\0": [b"", b"001:F:MRMD:7\0"]}, "PSI", retries=1)
    assert d.read_psi() == 7


def test_unplug_is_link_error():
    with pytest.raises(LinkError):
        make({b"001:R:MRMD\0": serial.SerialException("gone")}).read_psi()


def test_port_in_use_message():
    def busy(**kw):
        raise serial.SerialException("could not open port: PermissionError(13, 'Access is denied.')")
    with pytest.raises(LinkError, match="in use"):
        a.Additel161(a.ProtocolConfig("COM9"), "kPa", busy).open()


def test_scan_lists_only_transducers():
    opened = []

    def factory(**kw):
        if kw["port"] == "COM7":
            raise serial.SerialException("PermissionError(13, 'Access is denied.')")
        assert kw["port"] != "COM8", "Bluetooth ports must not be opened"
        good = {"COM4": 4800, "COM5": 38400}.get(kw["port"], 0)  # COM3 is something else
        # As on the real module, the first request after a wrong rate is lost.
        opened.append(FakeSerial({b"001:R:OCODE\0": [b"", REAL[b"001:R:OCODE\0"]]}, good, **kw))
        return opened[-1]

    ports = [SimpleNamespace(device=f"COM{n}", hwid="BTHENUM\\X" if n == 8 else "USB") for n in (3, 4, 5, 7, 8)]
    found, problems = a.scan_modules(ports, 1, serial_factory=factory)
    assert sorted((m.port, m.baud, m.serial) for m in found) == [("COM4", 4800, "DPSE000X00000"), ("COM5", 38400, "DPSE000X00000")]
    assert problems == ["COM7 is in use by another program, or access was denied"]
    assert all(p.closed for p in opened)
    assert all(b":R:" in sent for p in opened for sent in p.sent)


def test_simulator_profile():
    values = [profile_pressure(t / 10) for t in range(CYCLE * 10)]
    now = [0.0]
    sim = Simulator(noise_psi=0, clock=lambda: now[0])
    sim.open()
    now[0] = 10.0
    assert sim.read_psi() == pytest.approx(5000, abs=1)
    noisy = Simulator(clock=lambda: 10.0)
    noisy.open()
    assert all(v == round(v, 1) for v in (noisy.read_psi() for _ in range(50)))  # one decimal, like a real module
    assert 0 < max(values) - sim.identify().maximum <= 200 and -14 < min(values) < UNDERPRESSURE - 2  # shows both alerts
    resting = Simulator(clock=lambda: 2.0)
    resting.open()
    assert all(0 < resting.read_psi() < 5 for _ in range(200))  # it does not flicker around zero
