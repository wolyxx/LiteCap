# -*- mode: python ; coding: utf-8 -*-
# Сборка: pyinstaller LiteCap.spec  ->  dist\LiteCap\LiteCap.exe

a = Analysis(
    ["litecap.py"],          # лаунчер в корне: он импортирует пакет app
    pathex=[],
    binaries=[],
    datas=[("assets/icon.ico", "assets")],   # значок окна: в сборке ложится в _internal\assets
    hiddenimports=["pyaudiowpatch"],  # импорт внутри функций, анализ может не увидеть
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LiteCap",
    icon="assets/icon.ico",        # значок exe в проводнике
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,          # UPX портит библиотеки Qt
    console=False,      # без консольного окна, запуск двойным щелчком
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="LiteCap",
)
