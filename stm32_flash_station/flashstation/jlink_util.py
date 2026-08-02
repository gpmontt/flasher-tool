"""Shared helper to instantiate pylink.JLink honoring an optional dll_path.

If the .cfg defines dll_path, that explicit DLL/.so is used (handy when the
J-Link Software Pack is not installed and you prefer shipping the DLL next to
the .exe). Otherwise pylink auto-detects it from the system SEGGER install.
"""
from __future__ import annotations


def make_jlink(config):
    import pylink
    if config.dll_path:
        return pylink.JLink(lib=pylink.Library(dllpath=config.dll_path))
    return pylink.JLink()
