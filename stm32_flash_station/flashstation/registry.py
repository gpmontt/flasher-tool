"""Device registry: UUID dedup + CSV persistence.

Loads the already-known UUIDs at startup and offers thread-safe
queries/writes. The actual disk write is performed by the CsvLogger thread.
"""
from __future__ import annotations

import csv
import logging
import os
import threading

from .models import CSV_HEADER, FlashRecord

log = logging.getLogger("registry")


class DeviceRegistry:
    def __init__(self, csv_path: str):
        self.csv_path = csv_path
        self._lock = threading.Lock()
        self._known: set[str] = set()
        self._load_existing()

    def _load_existing(self) -> None:
        if not os.path.isfile(self.csv_path):
            return
        try:
            with open(self.csv_path, newline="", encoding="utf-8") as fh:
                reader = csv.DictReader(fh)
                for row in reader:
                    uuid = (row.get("uuid") or "").strip()
                    if uuid:
                        self._known.add(uuid)
            log.info("Loaded %d known UUID(s) from %s",
                     len(self._known), self.csv_path)
        except Exception as exc:
            log.warning("Could not read existing CSV: %s", exc)

    def is_known(self, uuid: str) -> bool:
        with self._lock:
            return uuid in self._known

    def mark_known(self, uuid: str) -> None:
        """Mark a UUID as known in memory (without writing to disk).

        Used by the worker right after flashing, so dedup is immediate even
        before the logger thread has persisted the row.
        """
        if uuid:
            with self._lock:
                self._known.add(uuid)

    def record(self, rec: FlashRecord) -> None:
        """Append the row to the CSV (writing the header if needed) and update the set."""
        with self._lock:
            new_file = not os.path.isfile(self.csv_path)
            directory = os.path.dirname(os.path.abspath(self.csv_path))
            os.makedirs(directory, exist_ok=True)
            with open(self.csv_path, "a", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                if new_file:
                    writer.writerow(CSV_HEADER)
                writer.writerow(rec.as_row())
            if rec.uuid:
                self._known.add(rec.uuid)
