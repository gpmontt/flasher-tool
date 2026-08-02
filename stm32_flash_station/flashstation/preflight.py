"""Startup checks: verify the environment can flash before running.

Distinguishes three common problems when deploying the executable to another
machine:
  1. Missing J-Link DLL    -> hard error, cannot continue.
  2. No probe connected    -> warning, it can be plugged in later.
  3. pyusb without libusb   -> warning, suggests using SEGGER enumeration.
"""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass
class Preflight:
    dll_ok: bool
    dll_msg: str
    probe_count: int
    probe_msg: str
    usb_ok: bool
    usb_msg: str
    fw_ok: bool
    fw_msg: str

    @property
    def can_run(self) -> bool:
        # Without the DLL there's nothing to do; the rest are warnings.
        return self.dll_ok


def _check_dll(config) -> tuple[bool, str]:
    try:
        from .jlink_util import make_jlink
        make_jlink(config)  # instantiating already tries to load the DLL
        return True, "J-Link DLL loaded successfully."
    except TypeError:
        # pylink raises TypeError('Expected to be given a valid DLL.')
        return False, "J-Link DLL not found (JLinkARM.dll / libjlinkarm.so)."
    except Exception as exc:
        return False, f"Failed to load the J-Link DLL: {exc}"


def _check_probe(config) -> tuple[int, str]:
    try:
        from .jlink_util import make_jlink
        jlink = make_jlink(config)
        try:
            emus = jlink.connected_emulators()
        finally:
            try:
                jlink.close()
            except Exception:
                pass
        if emus:
            serials = ", ".join(str(getattr(e, "SerialNumber", "?")) for e in emus)
            return len(emus), f"{len(emus)} probe(s) detected [S/N: {serials}]."
        return 0, "No J-Link probe detected."
    except Exception as exc:
        return 0, f"Could not enumerate probes: {exc}"


def _check_usb_backend(config) -> tuple[bool, str]:
    # Only relevant if we are NOT using SEGGER enumeration (which needs no libusb).
    if config.use_segger_enumeration:
        return True, "SEGGER DLL enumeration (libusb not required)."
    try:
        import usb.core
        list(usb.core.find(find_all=True))  # forces the backend to load
        return True, "USB backend (libusb) available."
    except Exception as exc:
        return False, (
            f"pyusb found no libusb backend ({exc}). "
            "Install libusb or set use_segger_enumeration=true in the .cfg."
        )


def _check_firmware(config) -> tuple[bool, str]:
    path = config.firmware_path
    if not path:
        return False, "No firmware path set ([firmware] path)."
    if not os.path.isfile(path):
        return False, f"Firmware file not found: {path}"
    try:
        size = os.path.getsize(path)
    except OSError as exc:
        return False, f"Firmware not readable: {exc}"
    if size == 0:
        return False, f"Firmware file is empty: {path}"
    ext = os.path.splitext(path)[1].lower()
    kind = {".hex": "Intel HEX", ".bin": "raw binary"}.get(ext)
    if kind is None:
        return True, f"Firmware present ({size} bytes), unrecognized extension '{ext}'."
    return True, f"Firmware OK: {kind}, {size} bytes ({os.path.basename(path)})."


def run_preflight(config) -> Preflight:
    dll_ok, dll_msg = _check_dll(config)
    if dll_ok:
        probe_count, probe_msg = _check_probe(config)
    else:
        probe_count, probe_msg = 0, "Skipped (DLL missing)."
    usb_ok, usb_msg = _check_usb_backend(config)
    fw_ok, fw_msg = _check_firmware(config)
    return Preflight(dll_ok, dll_msg, probe_count, probe_msg,
                     usb_ok, usb_msg, fw_ok, fw_msg)


REMEDIATION = """\
--------------------------------------------------------------------
  The environment is not ready to flash. Check:

  1. J-Link DLL not found:
     - Install SEGGER's "J-Link Software and Documentation Pack" on
       this machine, or
     - copy JLinkARM.dll (Windows) / libjlinkarm.so (Linux) next to
       the executable and set its path in [jlink] dll_path in the .cfg.

  2. Probe not detected (even if the DLL is present):
     - Check the USB cable and that the ST-Link/J-Link enumerates.
     - Confirm the driver (on Windows, J-Link uses the SEGGER driver).
     - If it's a converted ST-Link, verify the J-Link-OB conversion
       finished and it shows up as SEGGER (VID 0x1366).

  3. On the target machine, the simplest setup is:
       use_segger_enumeration = true
     so you only depend on the J-Link DLL and not on libusb.
--------------------------------------------------------------------"""
