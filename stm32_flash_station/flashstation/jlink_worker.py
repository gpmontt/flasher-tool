"""Worker thread: sole owner of the J-Link session.

Model (one board per fresh attach):
  1. If the probe is present, ensure a J-Link session is open.
  2. Detect a ready target (SWD connect or VTref) and read its UID.
  3. If the UID differs from the last handled board, it's a NEW board:
        - dedup vs the CSV; if new, flash, re-read the UID, classify.
        - enqueue the FlashRecord; then CLOSE the session.
  4. Closing after each board forces a fresh InitTarget/attach for the next
     one. This is essential: J-Link's session state does not recover cleanly
     when a target is physically removed while the session stays open (connect
     can spuriously succeed afterwards while memory reads fail). A fresh open
     avoids that "poisoned session" failure on the next board.

Only this thread touches the J-Link DLL. All DLL access is serialized against
the ProbeMonitor via the shared dll_lock (JLinkARM is not thread-safe).
"""
from __future__ import annotations

import logging
import os
import queue
import threading

from .models import FlashRecord, FlashResult
from .registry import DeviceRegistry

log = logging.getLogger("jlink_worker")


class FlashWorker(threading.Thread):
    def __init__(
        self,
        config,
        probe_monitor,
        registry: DeviceRegistry,
        result_queue: "queue.Queue[FlashRecord]",
        stop_event: threading.Event,
        dll_lock: threading.RLock,
        dry_run: bool = False,
    ):
        super().__init__(name="FlashWorker", daemon=True)
        self.cfg = config
        self.probe = probe_monitor
        self.registry = registry
        self.q = result_queue
        self.stop_event = stop_event
        self.dll_lock = dll_lock
        self._dry_run = dry_run

        self._jlink = None      # open pylink.JLink session (None when closed)
        self._fw_name = os.path.basename(config.firmware_path) if config.firmware_path else ""

    # ------------------------------------------------------------------ #
    #  J-Link session management
    # ------------------------------------------------------------------ #
    def _ensure_open(self) -> bool:
        if self._jlink is not None:
            return True
        import pylink
        from .jlink_util import make_jlink
        try:
            jlink = make_jlink(self.cfg)
            jlink.open()  # opens the first available emulator
            iface = (pylink.enums.JLinkInterfaces.SWD
                     if self.cfg.interface == "SWD"
                     else pylink.enums.JLinkInterfaces.JTAG)
            jlink.set_tif(iface)
            self._jlink = jlink
            log.info("J-Link session opened (%s).", self.cfg.interface)
            return True
        except Exception as exc:
            log.warning("Could not open J-Link: %s", exc)
            self._jlink = None
            return False

    def _close(self) -> None:
        if self._jlink is not None:
            try:
                self._jlink.close()
            except Exception:
                pass
            self._jlink = None

    def _read_vtref_mv(self) -> int:
        """VTref (target reference voltage) in mV. 0 if it can't be read."""
        try:
            return int(self._jlink.hardware_status.voltage)
        except Exception as exc:
            log.debug("Could not read VTref: %s", exc)
            return 0

    # ------------------------------------------------------------------ #
    #  Target detection (per power_detection)
    # ------------------------------------------------------------------ #
    def _connect_target(self) -> None:
        self._jlink.connect(self.cfg.device, speed=self.cfg.speed, verbose=False)

    def _acquire_target(self) -> tuple[bool, str]:
        """Try to attach to a live target. Returns (ok, reason).

        - vtref mode: gate on voltage, then connect.
        - swd_connect mode: connect and confirm with core_id.
        """
        if self.cfg.power_detection == "vtref":
            vtref = self._read_vtref_mv()
            if vtref < self.cfg.vtref_threshold_mv:
                return False, ""  # not enough power yet
            try:
                self._connect_target()
                return True, ""
            except Exception as exc:
                return False, str(exc)
        else:  # swd_connect
            try:
                self._connect_target()
                self._jlink.core_id()
                return True, ""
            except Exception as exc:
                return False, str(exc)

    # ------------------------------------------------------------------ #
    #  Target operations
    # ------------------------------------------------------------------ #
    def _read_uid(self) -> str:
        words = self._jlink.memory_read32(self.cfg.uid_address, self.cfg.uid_words)
        # Canonical format: words in address order, each as 8 hex digits.
        return "".join(f"{w & 0xFFFFFFFF:08X}" for w in words)

    @staticmethod
    def _is_valid_uid(uid: str) -> bool:
        """Reject sentinel reads (all-zero / all-FF).

        These appear as transients during a marginal SWD connection and are not
        real device IDs; treating them as boards would pollute the CSV.
        """
        u = uid.upper()
        return u.strip("0") != "" and u.strip("F") != ""

    def _flash(self) -> None:
        path = self.cfg.firmware_path
        if not path or not os.path.isfile(path):
            raise FileNotFoundError(f"Firmware not found: {path!r}")
        self._jlink.flash_file(path=path, addr=self.cfg.flash_address)

    def _handle_new_board(self, uid: str) -> FlashRecord:
        """Dedup, flash, and verify a board whose UID was already read."""
        if self.registry.is_known(uid) and not self.cfg.reflash_duplicates:
            return FlashRecord(
                uuid=uid, firmware="", result=FlashResult.WARNING,
                details="UID already registered; flashing skipped (duplicate).",
            )
        try:
            self._flash()
        except Exception as exc:
            return FlashRecord(
                uuid=uid, firmware=self._fw_name, result=FlashResult.ERROR_HAPPEN,
                details=f"Flashing failed: {exc}",
            )

        # Flash OK: mark known immediately (deterministic dedup).
        self.registry.mark_known(uid)

        try:
            self._jlink.reset()
            uid_after = self._read_uid()
        except Exception as exc:
            return FlashRecord(
                uuid=uid, firmware=self._fw_name, result=FlashResult.WARNING,
                details=f"Flash OK, but post-flash verification failed: {exc}",
            )
        if uid_after != uid:
            return FlashRecord(
                uuid=uid, firmware=self._fw_name, result=FlashResult.WARNING,
                details=f"UID changed after flashing ({uid} -> {uid_after}).",
            )
        return FlashRecord(
            uuid=uid, firmware=self._fw_name, result=FlashResult.SUCCESSFUL,
            details="Flash and verification OK.",
        )

    # ------------------------------------------------------------------ #
    #  Main thread loop
    # ------------------------------------------------------------------ #
    def run(self) -> None:
        mode = "DRY-RUN (no flashing)" if self._dry_run else self.cfg.power_detection
        log.info("Flash worker started. chip=%s | detection=%s | mode=%s",
                 self.cfg.device, self.cfg.power_detection, mode)

        last_uid = None  # UID of the board currently on the fixture (dedup)

        while not self.stop_event.is_set():
            if not self.probe.is_present():
                with self.dll_lock:
                    self._close()
                last_uid = None
                self.stop_event.wait(self.cfg.poll_interval_s)
                continue

            # All DLL access is serialized against the ProbeMonitor.
            with self.dll_lock:
                if self._ensure_open():
                    ready, reason = self._acquire_target()
                    if ready:
                        uid = None
                        try:
                            uid = self._read_uid()
                        except Exception as exc:
                            # Connected but memory unreadable: the target was
                            # removed (connect can spuriously succeed) or is
                            # protected. Drop the session so the next board
                            # attaches fresh, and don't log it as a flash error.
                            log.debug("Target unreadable (%s); resetting session.", exc)
                            self._close()
                            last_uid = None

                        if uid is not None and not self._is_valid_uid(uid):
                            # Sentinel read (all 0/F) during a marginal connect.
                            log.debug("Ignoring sentinel UID %s; resetting session.", uid)
                            self._close()
                            last_uid = None
                            uid = None

                        if uid is not None and uid != last_uid:
                            # A genuinely new board is on the fixture.
                            if self._dry_run:
                                seen = " [already in CSV]" if self.registry.is_known(uid) else ""
                                log.info("DRY-RUN: board OK - UID=%s%s (no flash, not logged).",
                                         uid, seen)
                            else:
                                log.info("Board detected (UID=%s). Processing...", uid)
                                try:
                                    record = self._handle_new_board(uid)
                                except Exception as exc:  # safety net
                                    record = FlashRecord(
                                        uuid=uid, firmware=self._fw_name,
                                        result=FlashResult.ERROR_HAPPEN,
                                        details=f"Unhandled exception: {exc}",
                                    )
                                self.q.put(record)
                            last_uid = uid
                            # Fresh attach for the next board (avoid poisoning).
                            self._close()
                        # uid == last_uid: same board still present -> ignore.
                    else:
                        # No target attached.
                        if last_uid is not None:
                            log.info("Board removed. Ready for the next one.")
                            last_uid = None
                            self._close()  # drop dangling session; next attach is fresh
                        # else: idle with no board -> keep the session, keep polling.

            self.stop_event.wait(self.cfg.poll_interval_s)

        with self.dll_lock:
            self._close()
        log.info("Flash worker stopped.")