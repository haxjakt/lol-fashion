"""Start the League of Legends Collection Manager."""

import sqlite3
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from app.gui.app_icon import application_icon
from app.gui.main_window import MainWindow
from app.gui.theme import load_theme
from app.storage.collection_store import CollectionStore


def main() -> int:
    application = QApplication(sys.argv)
    application.setWindowIcon(application_icon())
    load_theme(application)
    try:
        store = CollectionStore()
    except (OSError, sqlite3.Error) as error:
        QMessageBox.critical(None, "Collection database", f"Could not open the database: {error}")
        return 1
    with store:
        window = MainWindow(store)
        window.show()
        return application.exec()


if __name__ == "__main__":
    sys.exit(main())
