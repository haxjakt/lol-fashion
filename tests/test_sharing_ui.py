"""Exercise the import workflow and read-only friend views."""

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from app.gui import catalog_worker, skin_worker
from app.gui.main_window import MainWindow
from app.gui.skin_detail import SkinDetail
from app.models.catalog import Champion, Skin
from app.models.collection import AccountType, SkinStatus
from app.services.collection_sharing import export_collections
from app.storage.collection_store import CollectionStore

CHAMPION = Champion(103, "Ahri", "Ahri", "Ahri.png")


@pytest.fixture(scope="module")
def application():
    return QApplication.instance() or QApplication([])


def wait_until(application, condition):
    deadline = time.monotonic() + 5
    while not condition() and time.monotonic() < deadline:
        application.processEvents()
        time.sleep(0.005)
    application.processEvents()
    assert condition()


def test_import_choices_and_read_only_friend_navigation(application, tmp_path, monkeypatch):
    file = tmp_path / "shared.json"
    with CollectionStore(tmp_path / "source.sqlite3") as source:
        original = source.create_account("Alex Main")
        source.set_champion_owned(original.id, 103, True)
        source.set_skin_status(original.id, 103000, SkinStatus.OWNED)
        export_collections(source, [original.id], file)

    class FakeDragon:
        last_refresh_failed = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def catalog(self, refresh=False):
            return "16.1.1", [CHAMPION]

        def champion_icon(self, version, champion):
            return b""

        def skins(self, version, champion):
            return [Skin(103000, 0, "default")]

    monkeypatch.setattr(catalog_worker, "DataDragon", FakeDragon)
    monkeypatch.setattr(skin_worker, "DataDragon", FakeDragon)
    monkeypatch.setattr(SkinDetail, "_load_artwork", lambda self: None)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(file), ""))
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: pytest.fail(str(args)))
    choices = iter([QMessageBox.StandardButton.No, QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Yes,
                    QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(QMessageBox, "question", lambda *args: next(choices))

    with CollectionStore(tmp_path / "destination.sqlite3") as store:
        personal = store.create_account("Local")
        window = MainWindow(store)
        monkeypatch.setattr(window, "_choose_import_destination", lambda: AccountType.FRIEND)
        window.show()
        window.import_collection()
        friend = window.selected_account
        assert friend.display_name == "Alex Main"
        assert not window.rename_account_action.isEnabled()
        assert window.remove_friend_action.isEnabled()
        wait_until(application, lambda: CHAMPION.id in window.gallery.cards)
        QTest.mouseClick(window.gallery.cards[CHAMPION.id], Qt.MouseButton.LeftButton)
        view = window.champion_view
        wait_until(application, lambda: view.table.rowCount() == 1)
        assert not view.owned.isEnabled()
        assert not view.table.cellWidget(0, 1).isEnabled()
        item = view.table.item(0, 0)
        QTest.mouseClick(view.table.viewport(), Qt.MouseButton.LeftButton,
                         pos=view.table.visualItemRect(item).center())
        assert not window.skin_detail.status.isEnabled()
        window.account_crumb.click()
        window.account_list.setCurrentRow(0)
        assert window.selected_account.id == personal.id
        QTest.mouseClick(window.gallery.cards[CHAMPION.id], Qt.MouseButton.LeftButton)
        wait_until(application, lambda: view.table.rowCount() == 1)
        assert view.owned.isEnabled()
        assert view.table.cellWidget(0, 1).isEnabled()
        window.account_crumb.click()
        window._select_friend(friend.id)
        assert window.selected_account.id == friend.id

        with CollectionStore(tmp_path / "source.sqlite3") as source:
            source.set_skin_status(original.id, 103000, SkinStatus.CRAFTABLE)
            export_collections(source, [original.id], file)
        window.import_collection()  # Keep the existing copy.
        assert store.skin_status(friend.id, 103000) == SkinStatus.OWNED
        window.import_collection()  # Cancel the import.
        assert store.skin_status(friend.id, 103000) == SkinStatus.OWNED
        window.import_collection()  # Update the existing copy.
        assert store.skin_status(friend.id, 103000) == SkinStatus.CRAFTABLE
        window.remove_imported_collection()
        assert store.friend_collections() == []
        assert window.selected_account.id == personal.id
        assert store.get_account(personal.id) == personal
        window.close()
