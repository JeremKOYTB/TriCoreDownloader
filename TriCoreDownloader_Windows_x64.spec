import os
import sys
from PyInstaller.utils.hooks import collect_all, collect_submodules

base_dir = os.path.abspath(SPECPATH)

datas = []
for src_rel, dst_rel in (
    ("TriCoreDownloader/CAFE/titles_cafe.json", "TriCoreDownloader/CAFE"),
    ("TriCoreDownloader/CAFE/titlelist_wup_wiiu.csv", "TriCoreDownloader/CAFE"),
    ("TriCoreDownloader/CAFE/titlelist_wupv_vwii.csv", "TriCoreDownloader/CAFE"),
    ("TriCoreDownloader/CTR/titlelist_ctr.csv", "TriCoreDownloader/CTR"),
    ("TriCoreDownloader/CTR/titlelist_ktr.csv", "TriCoreDownloader/CTR"),
    ("TriCoreDownloader/Songs", "TriCoreDownloader/Songs"),
    ("TriCoreDownloader/Languages", "TriCoreDownloader/Languages"),
    ("icons", "icons"),
    ("icons/TriCoreDownloader.ico", "."),
    ("icons/TriCoreDownloader.png", "TriCoreDownloader"),
    ("Updater.py", "."),
):
    src_abs = os.path.join(base_dir, src_rel)
    if os.path.exists(src_abs):
        datas.append((src_abs, dst_rel))

binaries = []
if sys.platform == "win32":
    for folder in ("abi3t-compat", "DLLs", ""):
        candidate = os.path.join(sys.base_prefix, folder, "python3t.dll")
        if os.path.isfile(candidate):
            binaries += [
                (candidate, "."),
                (candidate, "cryptography/hazmat/bindings"),
                (candidate, "abi3t-compat"),
            ]
            break

hiddenimports = [
    "darkdetect",
    "PyQt6.QtSvg",
    "PyQt6.QtMultimedia",
    "Updater",
    "cryptography.hazmat.bindings._rust",
]
hiddenimports += collect_submodules("TriCoreDownloader.Languages")

for pkg in ("cryptography", "pyctr", "py7zr", "certifi"):
    tmp_ret = collect_all(pkg)
    datas += tmp_ret[0]
    binaries += tmp_ret[1]
    hiddenimports += tmp_ret[2]

a = Analysis(
    ["run_TriCoreDownloader.py"],
    pathex=[base_dir],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "PyQt6.QtWebEngineCore",
        "PyQt6.QtWebEngineWidgets",
        "PyQt6.QtWebChannel",
        "PyQt6.QtWebSockets",
        "PyQt6.QtQml",
        "PyQt6.QtQuick",
        "PyQt6.QtQuickWidgets",
        "PyQt6.Qt3DCore",
        "PyQt6.QtBluetooth",
        "PyQt6.QtPositioning",
        "PyQt6.QtPdf",
        "PyQt6.QtPdfWidgets",
        "PyQt6.QtDBus",
        "PyQt6.QtDesigner",
        "PyQt6.QtHelp",
        "PyQt6.QtMultimediaWidgets",
        "PyQt6.QtNfc",
        "PyQt6.QtOpenGL",
        "PyQt6.QtOpenGLWidgets",
        "PyQt6.QtPrintSupport",
        "PyQt6.QtRemoteObjects",
        "PyQt6.QtSensors",
        "PyQt6.QtSerialPort",
        "PyQt6.QtSpatialAudio",
        "PyQt6.QtSql",
        "PyQt6.QtTest",
        "PyQt6.QtTextToSpeech",
        "PyQt6.QtXml",
        "tkinter",
        "unittest",
        "pydoc",
        "doctest",
        "test",
        "idlelib",
        "ensurepip",
        "pip",
        "setuptools",
        "wheel",
    ],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [("O", None, "OPTION")],
    name="TriCoreDownloader_Windows_x64",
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
    icon=[os.path.join(base_dir, "icons", "TriCoreDownloader.ico")],
)
