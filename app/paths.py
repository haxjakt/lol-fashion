"""Resolve bundled resources and writable application data in source and portable builds."""

import os
import sys
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parents[1]
FROZEN = bool(getattr(sys, "frozen", False))
RESOURCE_ROOT = Path(getattr(sys, "_MEIPASS", SOURCE_ROOT)) if FROZEN else SOURCE_ROOT


def user_data_root(platform: str, environ: dict[str, str], home: Path) -> Path:
    override = environ.get("LOL_COLLECTION_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if platform == "win32":
        return Path(environ.get("LOCALAPPDATA") or home / "AppData" / "Local") / "LoLCollectionManager"
    if platform == "darwin":
        return home / "Library" / "Application Support" / "LoLCollectionManager"
    return Path(environ.get("XDG_DATA_HOME") or home / ".local" / "share") / "lol-collection-manager"


# Source checkouts keep their existing local collections. Bundles use a writable
# per-user directory, which can be overridden with LOL_COLLECTION_DATA_DIR.
DATA_ROOT = user_data_root(sys.platform, os.environ, Path.home()) if FROZEN else SOURCE_ROOT
DATABASE_PATH = DATA_ROOT / "data" / "collections.sqlite3"
CACHE_ROOT = DATA_ROOT / "cache"


def theme_path() -> Path:
    if FROZEN:
        external = Path(sys.executable).resolve().parent / "themes" / "default.qss"
        if external.is_file():
            return external
    return RESOURCE_ROOT / "themes" / "default.qss"
