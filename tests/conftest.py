# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
import os

import pytest

from pylog3.services.logger import EventLogger


@pytest.fixture(autouse=True)
def close_loggers(monkeypatch):
    """A failed test can leave its logger open, and its thread would keep Python running forever."""
    opened, init = [], EventLogger.__init__

    def remember(self, *args, **kwargs):
        init(self, *args, **kwargs)
        opened.append(self)

    monkeypatch.setattr(EventLogger, "__init__", remember)
    yield
    for logger in opened:
        logger.close(5)


def pytest_runtest_logreport(report):
    """On GitHub, also show failures on the run's page, because reading the log needs a sign-in."""
    if report.failed and "GITHUB_ACTIONS" in os.environ:
        text = report.longreprtext[-1500:].replace("%", "%25").replace("\r", "").replace("\n", "%0A")
        print(f"\n::error title={report.nodeid.replace(':', '%3A').replace(',', '%2C')}::{text}")
