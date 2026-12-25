"""Application icon shared by windows and the desktop shell."""

from PySide6.QtGui import QIcon

from app.paths import RESOURCE_ROOT

ASSETS = RESOURCE_ROOT / "assets"


def application_icon() -> QIcon:
    icon = QIcon(str(ASSETS / "app-icon.png"))
    icon.addFile(str(ASSETS / "app-icon.ico"))
    return icon
