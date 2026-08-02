# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the STM32F4 flashing station (ONEFILE build).

Produces a single executable (dist/stm32flasher(.exe)) with all Python
dependencies bundled inside. On launch it self-extracts to a temp folder.

The configuration.cfg and firmware/ folder are NOT bundled: they are placed
next to the executable (see build.sh / build.bat) so the operator can edit them.
Path resolution uses the real executable location (sys.executable), not the
temp extraction dir, so those files are always found next to the .exe.

Build:
    pyinstaller stm32flasher.spec
Output:
    dist/stm32flasher(.exe)
"""

block_cipher = None

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[],
    # pyusb backends are loaded dynamically: they must be declared explicitly.
    hiddenimports=[
        'usb.backend.libusb1',
        'usb.backend.libusb0',
        'usb.backend.openusb',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# ONEFILE: everything (binaries, data) is folded into the single EXE.
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='stm32flasher',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,           # UPX can break DLLs / trigger AV; keep it False.
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,        # console app (shows the live log).
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
