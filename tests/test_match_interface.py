"""Match selection, stored Cosmic example and main-window results."""

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QDialog

from app.gui import match_results
from app.gui.main_window import MainWindow
from app.models.catalog import Skin
from app.models.collection import Account, AccountType, SkinStatus
from app.models.sharing import SharedAccount
from app.models.skin_sets import SetMember
from app.services.match_session import load_match_session, match_rows
from app.storage.collection_store import CollectionStore


def wait_until(app, condition):
    deadline = time.monotonic() + 5
    while not condition() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()
    assert condition()


def test_selection_limits_friends_to_four():
    app = QApplication.instance() or QApplication([])
    friends = [("Group", Account(str(i), "Friend", AccountType.FRIEND)) for i in range(5)]
    dialog = match_results.FriendMatchDialog(
        friends, Account("r", "Main", AccountType.PERSONAL)
    )
    for i in range(4):
        dialog.accounts.item(i).setCheckState(Qt.CheckState.Checked)
    assert len(dialog.selected_ids()) == 4
    assert not dialog.accounts.item(4).flags() & Qt.ItemFlag.ItemIsEnabled
    dialog.accounts.item(0).setCheckState(Qt.CheckState.Unchecked)
    assert dialog.accounts.item(4).flags() & Qt.ItemFlag.ItemIsEnabled
    dialog.close()


def test_cosmic_match_in_main_window(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    image = QImage(72, 112, QImage.Format.Format_RGB32)
    image.fill(QColor("blue"))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.ReadWrite)
    assert image.save(buffer, "PNG")
    content = bytes(buffer.data())

    class FakeDragon:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def skins(self, version, champion):
            return [Skin(22011, 11, "Cosmic Queen Ashe")] if champion.id == 22 else [
                Skin(117014, 14, "Cosmic Enchantress Lulu")]

        def skin_loading(self, version, champion, skin):
            return content

    monkeypatch.setattr(match_results, "DataDragon", FakeDragon)
    from app.gui.champion_gallery import ChampionGallery
    monkeypatch.setattr(ChampionGallery, "load", lambda *args: None)

    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        personal = store.create_account("Zephyr Daughter")
        store.set_selected_account(personal.id)
        store.set_skin_status(personal.id, 22011, SkinStatus.OWNED)
        friend = store.import_accounts([
            SharedAccount("secondary", "Secondary", {}, {117014: SkinStatus.OWNED})
        ], None, set())[0]
        cosmic = store.skin_sets.create_set("Cosmic")
        store.skin_sets.add_member(cosmic.id, SetMember(22, "Ashe", "Ashe", 22011, "Cosmic Queen Ashe"))
        store.skin_sets.add_member(cosmic.id, SetMember(117, "Lulu", "Lulu", 117014, "Cosmic Enchantress Lulu"))
        session = load_match_session(store, personal.id, [friend.id])
        assert len(match_rows(session)) == 1

        def select_friend(dialog):
            dialog.accounts.item(0).setCheckState(Qt.CheckState.Checked)
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(match_results.FriendMatchDialog, "exec", select_friend)
        window = MainWindow(store)
        window.gallery.version = "16.24.1"
        window.find_matches_action.trigger()
        page = window.match_results
        wait_until(app, lambda: page.table.rowCount() == 1)
        assert window.pages.currentWidget() is page
        assert page.table.columnCount() == 3
        assert page.table.item(0, 0).text() == "Cosmic\nComplete"
        assert page.table.horizontalHeaderItem(1).text() == "Zephyr Daughter"
        assert page.table.horizontalHeaderItem(2).text() == "Secondary"
        wait_until(app, lambda: all(
            page.table.cellWidget(0, col).layout().itemAt(0).widget().pixmap() is not None
            and not page.table.cellWidget(0, col).layout().itemAt(0).widget().pixmap().isNull()
            for col in (1, 2)
        ))
        page.back_requested.emit()
        assert window.pages.currentWidget() is window.gallery
        window.close()


def test_empty_match_and_stale_results(tmp_path):
    app = QApplication.instance() or QApplication([])
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        personal = store.create_account("Main")
        friend = store.import_accounts([SharedAccount("f", "Friend", {}, {})], None, set())[0]
        page = match_results.MatchResultsPage()
        page.open(load_match_session(store, personal.id, [friend.id]), "16.24.1")
        wait_until(app, lambda: "No shared" in page.message.text())
        old = page.generation
        page.stop()
        page._show_matches(old, [])
        assert page.table.rowCount() == 0
        page.close()
