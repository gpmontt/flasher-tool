"""Robust path resolution for both dev runs and the PyInstaller executable.

When the app is "frozen" (PyInstaller), editable files (configuration.cfg,
firmware, CSV) must live NEXT TO the executable, not inside the bundle. These
helpers resolve relative paths against that directory.
"""
from __future__ import annotations

import os
import sys


def is_frozen() -> bool:
    return getattr(sys, "frozen", False)


def app_dir() -> str:
    """Application base directory.

    - Frozen: the directory containing the executable (next to the .exe).
    - Development: the project root (one directory above flashstation/).
    """
    if is_frozen():
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resolve(path: str) -> str:
    """Turn a relative path into an absolute one against app_dir()."""
    if not path:
        return path
    return path if os.path.isabs(path) else os.path.normpath(os.path.join(app_dir(), path))
