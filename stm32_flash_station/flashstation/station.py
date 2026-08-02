"""Orchestrator: wires up the queue, the registry and the three threads, and coordinates shutdown."""
from __future__ import annotations

import logging
import queue
import threading

from .config import Config
from .csv_logger import CsvLogger
from .jlink_worker import FlashWorker
from .models import FlashRecord
from .registry import DeviceRegistry
from .usb_monitor import ProbeMonitor

log = logging.getLogger("station")


class FlashStation:
    # How long to wait for the worker to finish an in-progress board (e.g. a
    # flash mid-write) before giving up on a clean close.
    WORKER_SHUTDOWN_TIMEOUT_S = 20

    def __init__(self, config: Config, dry_run: bool = False):
        self.cfg = config
        self.dry_run = dry_run
        self.stop_event = threading.Event()
        self._stopping = False
        self.result_queue: "queue.Queue[FlashRecord]" = queue.Queue()
        self.registry = DeviceRegistry(config.csv_path)
        # Serializes all SEGGER DLL access (JLinkARM is not thread-safe) between
        # the ProbeMonitor and the FlashWorker.
        self.dll_lock = threading.RLock()

        self.monitor = ProbeMonitor(config, self.stop_event, self.dll_lock)
        self.logger = CsvLogger(self.result_queue, self.registry, self.stop_event)
        self.worker = FlashWorker(
            config, self.monitor, self.registry, self.result_queue, self.stop_event,
            self.dll_lock, dry_run=dry_run,
        )

    def start(self) -> None:
        log.info("Starting flash station...")
        self.monitor.start()
        self.logger.start()
        self.worker.start()

    def stop(self) -> None:
        # Idempotent: the signal handler and wait() may both call this.
        if self._stopping:
            return
        self._stopping = True

        log.info("Stopping station...")
        self.stop_event.set()

        # The worker may be mid-flash: give it room to finish the current board
        # so we never abort a flash halfway. When it returns, it closes the
        # J-Link session itself (in FlashWorker.run's cleanup).
        self.worker.join(timeout=self.WORKER_SHUTDOWN_TIMEOUT_S)
        if self.worker.is_alive():
            log.warning("Worker still busy (long flash?); the probe will be "
                        "released when it finishes.")

        self.monitor.join(timeout=5)

        # Logger drains any remaining records, then exits (bounded wait so
        # shutdown can never hang).
        self.logger.join(timeout=5)

        log.info("Station stopped. Resources released.")

    def wait(self) -> None:
        """Block the main thread until Ctrl+C."""
        try:
            while not self.stop_event.is_set():
                self.stop_event.wait(0.5)
        except KeyboardInterrupt:
            pass
