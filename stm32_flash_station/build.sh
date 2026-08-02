#!/usr/bin/env bash
# Build the single-file executable and prepare the distribution folder.
# IMPORTANT: PyInstaller does NOT cross-compile. Build on the SAME OS/arch as the
# target machine (a Windows .exe is built on Windows).
set -e

python3 -m pip install -r requirements.txt pyinstaller

# Clean previous builds
rm -rf build dist

# Build (onefile) from the spec
pyinstaller stm32flasher.spec

# Place the editable files NEXT TO the single executable (in dist/)
cp configuration.cfg dist/
mkdir -p dist/firmware
echo "Put your binary here and point [firmware] path in configuration.cfg" \
    > dist/firmware/README.txt

echo
echo "Done. Distribute the whole dist/ folder:"
echo "  dist/stm32flasher      (the single executable)"
echo "  dist/configuration.cfg (editable)"
echo "  dist/firmware/         (your binary)"
