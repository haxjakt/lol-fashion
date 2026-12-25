"""Verify account naming and selective imports in the sharing UI."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from app.gui import main_window
from app.gui.account_selection_dialog import ImportDialog
from app.gui.champion_gallery import ChampionGallery
from app.gui.main_window import MainWindow
from app.models.collection import AccountType
from app.models.sharing import SharedAccount
from app.services.collection_sharing import export_collections
from app.storage.collection_store import CollectionStore


@pytest.fixture(scope="module")
def application():
    return QApplication.instance() or QApplication([])


def test_import_dialog_allows_selecting_subset(application):
    records = [SharedAccount("a", "Alpha", {}, {}), SharedAccount("b", "Beta", {}, {})]
    dialog = ImportDialog(records)
    assert dialog.selected_ids() == ["a", "b"]
    dialog.accounts.item(0).setCheckState(Qt.CheckState.Unchecked)
    assert dialog.selected_ids() == ["b"]
    dialog.accounts.item(1).setCheckState(Qt.CheckState.Unchecked)
    assert not dialog.buttons.button(dialog.buttons.StandardButton.Ok).isEnabled()
    dialog.close()


def test_import_uses_content_names_and_only_selected_accounts(application, tmp_path, monkeypatch):
    file = tmp_path / "Misleading Filename.json"
    with CollectionStore(tmp_path / "source.sqlite3") as source:
        alpha = source.create_account("Alpha Main")
        beta = source.create_account("Beta Alt")
        export_collections(source, [alpha.id, beta.id], file)

    class SelectBeta:
        def __init__(self, records, parent):
            assert [r.display_name for r in records] == ["Alpha Main", "Beta Alt"]

        def exec(self):
            return QDialog.DialogCode.Accepted

        def selected_ids(self):
            return [beta.id]

    monkeypatch.setattr(ChampionGallery, "load", lambda self, refresh=False: None)
    monkeypatch.setattr(main_window, "ImportDialog", SelectBeta)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(file), ""))
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    with CollectionStore(tmp_path / "destination.sqlite3") as store:
        window = MainWindow(store)
        monkeypatch.setattr(window, "_choose_import_destination", lambda: AccountType.FRIEND)
        window.import_collection()
        assert [a.display_name for _, a in store.friend_collections()] == ["Beta Alt"]
        assert window.friends_list.item(0).text() == "Beta Alt"
        assert window.selected_account.display_name == "Beta Alt"
        window.friends_toggle.click()
        assert window.friends_list.isHidden()
        assert window.selected_account.display_name == "Beta Alt"
        window.friends_toggle.click()
        assert not window.friends_list.isHidden()
        window.close()


def test_export_suggests_account_name_for_single_selection(application, tmp_path, monkeypatch):
    selected = []
    hints = []

    class SelectAccounts:
        def __init__(self, accounts, parent):
            pass

        def exec(self):
            return QDialog.DialogCode.Accepted

        def selected_ids(self):
            return selected

    def save_dialog(parent, title, filename, file_filter):
        hints.append(filename)
        return "", ""

    monkeypatch.setattr(ChampionGallery, "load", lambda self, refresh=False: None)
    monkeypatch.setattr(main_window, "ExportDialog", SelectAccounts)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", save_dialog)
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        first = store.create_account("Zephyr Daughter")
        second = store.create_account("Secondary")
        window = MainWindow(store)
        selected[:] = [first.id]
        window.export_collection()
        selected[:] = [first.id, second.id]
        window.export_collection()
        assert hints == ["Zephyr Daughter.json", "collections.json"]
        window.close()
