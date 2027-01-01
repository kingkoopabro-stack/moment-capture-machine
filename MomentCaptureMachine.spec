# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Moment Capture Machine (one-file, windowed).

ffmpeg.exe must sit next to this spec when the build runs (CI downloads
it); it is bundled into the .exe and unpacked to the temp dir at launch.
"""

import os

icon = "app.ico" if os.path.exists("app.ico") else None

a = Analysis(
    ["moment_capture_machine.py"],
    pathex=[],
    binaries=[("ffmpeg.exe", ".")],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="MomentCaptureMachine",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon,
)
