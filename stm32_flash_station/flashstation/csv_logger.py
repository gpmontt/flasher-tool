"""Consumer thread: takes FlashRecords off a queue and persists them via the registry.

Keeps disk I/O out of the flashing thread so the pipeline never blocks.
"""
from __future__ import annotations

import logging
import queue
import threading

from .models import FlashRecord
from .registry import DeviceRegistry

log = logging.getLogger("csv_logger")


class CsvLogger(threading.Thread):
    def __init__(
        self,
        result_queue: "queue.Queue[FlashRecord]",
        registry: DeviceRegistry,
        stop_event: threading.Event,
    ):
        super().__init__(name="CsvLogger", daemon=True)
        self.q = result_queue
        self.registry = registry
        self.stop_event = stop_event

    def run(self) -> None:
        log.info("CSV logger started -> %s", self.registry.csv_path)
        while not self.stop_event.is_set() or not self.q.empty():
            try:
                rec = self.q.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self.registry.record(rec)
                log.info("[%s] uuid=%s fw=%s :: %s",
                         rec.result.value.upper(), rec.uuid or "-",
                         rec.firmware or "-", rec.details)
            except Exception as exc:
                log.error("Error writing CSV: %s", exc)
            finally:
                self.q.task_done()
        log.info("CSV logger stopped.")
