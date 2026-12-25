# Build on each target operating system with tools/build_portable.py.
import sys
from pathlib import Path

root = Path(SPECPATH).parent
a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[
        (str(root / "assets" / "app-icon.png"), "assets"),
        (str(root / "assets" / "app-icon.ico"), "assets"),
        (str(root / "themes" / "default.qss"), "themes"),
    ],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="LoLCollectionManager",
    icon=str(root / "assets" / "app-icon.ico") if sys.platform == "win32" else None,
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="LoLCollectionManager", upx=False)
