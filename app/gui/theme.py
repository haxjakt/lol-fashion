"""Load the user-editable Qt stylesheet from disk."""

import logging
from pathlib import Path

from PySide6.QtWidgets import QApplication

from app.paths import theme_path

DEFAULT_THEME_PATH = theme_path()
logger = logging.getLogger(__name__)


def load_theme(application: QApplication, path: Path = DEFAULT_THEME_PATH) -> bool:
    """Apply a stylesheet, leaving Qt's current appearance intact if it cannot be read."""
    try:
        stylesheet = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        logger.warning("Could not load stylesheet %s: %s", path, error)
        return False

    application.setStyleSheet(stylesheet)
    return True
