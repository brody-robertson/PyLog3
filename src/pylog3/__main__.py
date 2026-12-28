# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
import argparse
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(prog="PyLog3")
    parser.add_argument("--self-test", type=Path, metavar="FOLDER",
                        help="run a short simulated session, write results to FOLDER and exit")
    args = parser.parse_args()

    from pylog3.config import APP_DIR

    folder = args.self_test or APP_DIR
    folder.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(threadName)s %(name)s: %(message)s",
        handlers=[RotatingFileHandler(folder / "pylog3.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")],
    )
    try:
        if args.self_test:
            from pylog3.selftest import run

            return run(args.self_test.resolve())
        from pylog3.ui.app import App

        App().run()
        return 0
    except Exception:
        logging.exception("fatal error")
        raise


if __name__ == "__main__":
    sys.exit(main())
