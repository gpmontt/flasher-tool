"""Loading and validation of configuration.cfg."""
from __future__ import annotations

import configparser
import os
from dataclasses import dataclass

from .paths import resolve


@dataclass
class Config:
    # [jlink]
    device: str
    interface: str            # "SWD" | "JTAG"
    speed: object             # int (kHz) or "auto"
    vid: int
    pids: list[int]
    use_segger_enumeration: bool
    dll_path: str             # explicit path to JLinkARM.dll/.so; "" = autodetect
    # [firmware]
    firmware_path: str
    flash_address: int
    # [uid]
    uid_address: int
    uid_words: int
    # [power]
    power_detection: str      # "vtref" | "swd_connect"
    vtref_threshold_mv: int
    # [output]
    csv_path: str
    reflash_duplicates: bool
    # [general]
    poll_interval_s: float


def _to_int(value: str) -> int:
    """Parse a decimal or 0x-hex string into an int."""
    return int(value.strip(), 0)


def _to_pid_list(value: str) -> list[int]:
    value = value.strip()
    if not value:
        return []
    return [_to_int(tok) for tok in value.replace(";", ",").split(",") if tok.strip()]


def _to_speed(value: str):
    value = value.strip()
    return value if value.lower() == "auto" else _to_int(value)


def load_config(path: str = "configuration.cfg") -> Config:
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Configuration file not found: {path}")

    parser = configparser.ConfigParser(inline_comment_prefixes=(";", "#"))
    parser.read(path)

    j = parser["jlink"]
    fw = parser["firmware"]
    uid = parser["uid"]
    pw = parser["power"]
    out = parser["output"]
    gen = parser["general"]

    return Config(
        device=j.get("device", "STM32F407VG").strip(),
        interface=j.get("interface", "SWD").strip().upper(),
        speed=_to_speed(j.get("speed", "4000")),
        vid=_to_int(j.get("vid", "0x1366")),
        pids=_to_pid_list(j.get("pids", "")),
        use_segger_enumeration=j.getboolean("use_segger_enumeration", False),
        dll_path=resolve(j.get("dll_path", "").strip()),
        firmware_path=resolve(fw.get("path", "").strip()),
        flash_address=_to_int(fw.get("flash_address", "0x08000000")),
        uid_address=_to_int(uid.get("address", "0x1FFF7A10")),
        uid_words=_to_int(uid.get("words", "3")),
        vtref_threshold_mv=_to_int(pw.get("vtref_threshold_mv", "1500")),
        power_detection=(
            pw.get("detection", "vtref").strip().lower()
            if pw.get("detection", "vtref").strip().lower() in ("vtref", "swd_connect")
            else "vtref"
        ),
        csv_path=resolve(out.get("csv_path", "./flash_log.csv").strip()),
        reflash_duplicates=out.getboolean("reflash_duplicates", False),
        poll_interval_s=gen.getfloat("poll_interval_s", 1.0),
    )
