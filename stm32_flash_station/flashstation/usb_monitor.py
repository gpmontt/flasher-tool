"""Monitor thread: detects the J-Link flasher by VID:PID over USB.

Primary strategy: pyusb (raw USB). On Windows the J-Link uses a WinUSB driver
that pyusb typically can't see (no libusb backend), so this monitor auto-falls
back to enumerating through the SEGGER DLL (connected_emulators) - the same DLL
the worker already needs. You can also force it with use_segger_enumeration.

Because the SEGGER DLL (JLinkARM) is not thread-safe, every DLL call here is
serialized with the shared dll_lock also held by the FlashWorker.
"""
from __future__ import annotations

import logging
import threading
from typing import Callable, Optional

log = logging.getLogger("usb_monitor")


class ProbeMonitor(threading.Thread):
    def __init__(
        self,
        config,
        stop_event: threading.Event,
        dll_lock: threading.RLock,
        on_change: Optional[Callable[[bool], None]] = None,
    ):
        super().__init__(name="ProbeMonitor", daemon=True)
        self.cfg = config
        self.stop_event = stop_event
        self.dll_lock = dll_lock
        self.on_change = on_change
        self._present = threading.Event()
        self._force_segger = False       # set once pyusb is found unusable
        self._warned_fallback = False

    # --- public, thread-safe API ---
    def is_present(self) -> bool:
        return self._present.is_set()

    # --- detection ---
    def _find_via_pyusb(self) -> int:
        import usb.core  # lazy import: the app starts even without a backend
        devices = usb.core.find(find_all=True, idVendor=self.cfg.vid)
        count = 0
        for dev in devices:
            if self.cfg.pids and dev.idProduct not in self.cfg.pids:
                continue
            count += 1
        return count

    def _find_via_segger(self) -> int:
        from .jlink_util import make_jlink
        with self.dll_lock:  # serialize with the worker's DLL access
            jlink = make_jlink(self.cfg)
            try:
                return len(jlink.connected_emulators())
            finally:
                try:
                    jlink.close()
                except Exception:
                    pass

    def _count_probes(self) -> int:
        if self.cfg.use_segger_enumeration or self._force_segger:
            return self._find_via_segger()
        try:
            return self._find_via_pyusb()
        except Exception as exc:
            # No libusb backend (typical on Windows). Fall back to the SEGGER
            # DLL automatically so the tool isn't dead-in-the-water, and stick
            # with it for the rest of the session.
            if not self._warned_fallback:
                log.warning("pyusb backend unavailable (%s); using SEGGER DLL "
                            "enumeration instead.", exc)
                self._warned_fallback = True
            self._force_segger = True
            return self._find_via_segger()

    def run(self) -> None:
        log.info("USB monitor started (VID=0x%04X).", self.cfg.vid)
        while not self.stop_event.is_set():
            try:
                present = self._count_probes() > 0
            except Exception as exc:  # permissions, DLL busy, etc.
                log.warning("Probe detection failed: %s", exc)
                present = False

            if present and not self._present.is_set():
                self._present.set()
                log.info("J-Link CONNECTED.")
                if self.on_change:
                    self.on_change(True)
            elif not present and self._present.is_set():
                self._present.clear()
                log.info("J-Link DISCONNECTED.")
                if self.on_change:
                    self.on_change(False)

            self.stop_event.wait(self.cfg.poll_interval_s)
        log.info("USB monitor stopped.")
