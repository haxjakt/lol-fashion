"""Build a one-folder portable application and ZIP on the current OS."""

import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    if sys.platform not in ("win32", "linux"):
        raise SystemExit("Portable builds currently support Windows and Linux.")
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build" / "pyinstaller"),
        str(ROOT / "packaging" / "portable.spec"),
    ], cwd=ROOT, check=True)
    bundle = ROOT / "dist" / "LoLCollectionManager"
    (bundle / "themes").mkdir(exist_ok=True)
    shutil.copy2(ROOT / "themes" / "default.qss", bundle / "themes" / "default.qss")
    system = "windows" if sys.platform == "win32" else "linux"
    arch = platform.machine().lower()
    archive = shutil.make_archive(
        str(ROOT / "dist" / f"LoLCollectionManager-{system}-{arch}"),
        "zip", root_dir=bundle.parent, base_dir=bundle.name,
    )
    print(f"Created {archive}")


if __name__ == "__main__":
    main()
