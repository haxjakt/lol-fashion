"""Check the packaged application icon and its transparent corners."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from app.gui.app_icon import ASSETS, application_icon


def test_circular_icon_assets():
    app = QApplication.instance() or QApplication([])
    image = QImage(str(ASSETS / "app-icon.png"))
    assert not image.isNull()
    assert image.width() == image.height() == 256
    assert image.pixelColor(0, 0).alpha() == 0
    assert image.pixelColor(255, 255).alpha() == 0
    assert image.pixelColor(128, 128).alpha() == 255
    assert (ASSETS / "app-icon.ico").is_file()
    app.setWindowIcon(application_icon())
    assert not app.windowIcon().isNull()
