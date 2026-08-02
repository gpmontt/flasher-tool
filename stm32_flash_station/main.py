#!/usr/bin/env python3
"""Entry point for the STM32F4 / J-Link flashing station.

Usage:
    python main.py [--config configuration.cfg] [--verbose]

Keep the J-Link connected and insert/power boards one by one: each new board is
flashed, its UID is read, and it's logged to the CSV. Ctrl+C to exit.
"""
from __future__ import annotations

import argparse
import logging
import os
import signal
import sys

from flashstation.config import load_config
from flashstation.paths import resolve
from flashstation.preflight import REMEDIATION, run_preflight
from flashstation.station import FlashStation


def setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s [%(name)s] %(message)s",
        datefmt="%H:%M:%S",
    )
    if not verbose:
        # pylink dumps a full InitTarget/CoreSight report on every attach and a
        # line per connect, which floods the console during board swaps. Keep
        # only its warnings/errors unless the user asked for verbose output.
        for name in ("pylink", "pylink.jlink"):
            logging.getLogger(name).setLevel(logging.WARNING)


def main() -> int:
    parser = argparse.ArgumentParser(description="STM32F4 flashing station over J-Link")
    parser.add_argument("--config", default="configuration.cfg",
                        help="Path to the configuration file (.cfg)")
    parser.add_argument("--verbose", action="store_true", help="Debug logging")
    parser.add_argument("--skip-preflight", action="store_true",
                        help="Skip the environment check at startup")
    parser.add_argument("--dry-run", action="store_true",
                        help="Detect boards and read their UID, but do NOT flash "
                             "or write to the CSV (bench connectivity check)")
    args = parser.parse_args()

    setup_logging(args.verbose)
    log = logging.getLogger("main")

    # The .cfg is looked up next to the executable (or the project root in dev).
    config_path = resolve(args.config)
    try:
        config = load_config(config_path)
    except Exception as exc:
        log.error("Error loading configuration (%s): %s", config_path, exc)
        return 1

    # --- Environment check ---
    if not args.skip_preflight:
        pf = run_preflight(config)
        log.info("J-Link DLL : %s", pf.dll_msg)
        log.info("Probe      : %s", pf.probe_msg)
        log.info("USB backend: %s", pf.usb_msg)
        log.info("Firmware   : %s", pf.fw_msg)
        if not pf.can_run:
            print(REMEDIATION)
            return 2
        if pf.probe_count == 0:
            log.warning("Starting without a probe; it will be detected when connected.")
        if not pf.fw_ok and not args.dry_run:
            log.warning("Firmware issue; boards will fail to flash until it's fixed.")

    station = FlashStation(config, dry_run=args.dry_run)

    interrupted = {"count": 0}

    def handle_signal(signum, frame):
        interrupted["count"] += 1
        if interrupted["count"] >= 2:
            log.warning("Second interrupt - forcing exit.")
            os._exit(130)  # immediate; skip graceful shutdown
        log.info("Interrupt received - finishing the current board and shutting "
                 "down cleanly... (press Ctrl+C again to force)")
        station.stop_event.set()

    signal.signal(signal.SIGINT, handle_signal)
    try:
        signal.signal(signal.SIGTERM, handle_signal)
    except (ValueError, AttributeError, OSError):
        pass  # SIGTERM may be unavailable on some platforms

    station.start()
    if args.dry_run:
        log.info("DRY-RUN mode: boards are detected and their UID is read, "
                 "but nothing is flashed or logged.")
    else:
        log.info("Station ready. Energize boards to flash them; each new one is logged.")
    log.info("Press Ctrl+C to stop (releases the probe and flushes the log).")
    station.wait()
    station.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())