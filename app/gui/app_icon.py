"""Application icon shared by windows and the desktop shell."""

from pathlib import Path

from PySide6.QtGui import QIcon

ASSETS = Path(__file__).resolve().parents[2] / "assets"


def application_icon() -> QIcon:
    icon = QIcon(str(ASSETS / "app-icon.png"))
    icon.addFile(str(ASSETS / "app-icon.ico"))
    return icon
