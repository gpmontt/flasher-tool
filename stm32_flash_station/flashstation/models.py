"""Data models: flashing result states and log record."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class FlashResult(str, Enum):
    """Possible outcomes of a flashing attempt."""
    SUCCESSFUL = "successful"
    WARNING = "warning"
    ERROR_HAPPEN = "error_happen"


# CSV header (fixed order).
CSV_HEADER = ["timestamp", "uuid", "flashed_firmware", "result", "details"]


@dataclass
class FlashRecord:
    """A single row of the flash log."""
    uuid: str
    firmware: str
    result: FlashResult
    details: str = ""
    timestamp: str = field(
        default_factory=lambda: datetime.now().isoformat(timespec="seconds")
    )

    def as_row(self) -> list[str]:
        return [self.timestamp, self.uuid, self.firmware, self.result.value, self.details]
