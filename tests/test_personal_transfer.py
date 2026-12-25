"""Personal collection transfers and removal."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from app.gui.champion_gallery import ChampionGallery
from app.gui.main_window import MainWindow
from app.models.collection import AccountType, SkinStatus
from app.models.sharing import SharedAccount
from app.models.skin_sets import SetMember
from app.services.collection_sharing import export_collections, read_shared_collection
from app.storage.collection_store import CollectionStore


def test_personal_transfer_keeps_identity_statuses_and_sets(tmp_path):
    file = tmp_path / "renamed-file.json"
    with CollectionStore(tmp_path / "laptop.sqlite3") as laptop:
        original = laptop.create_account("Main")
        laptop.set_champion_owned(original.id, 103, True)
        laptop.set_skin_status(original.id, 103001, SkinStatus.CRAFTABLE)
        skin_set = laptop.skin_sets.create_set("Example")
        laptop.skin_sets.add_member(skin_set.id, SetMember(103, "Ahri", "Ahri", 103001, "Example Ahri"))
        export_collections(laptop, [original.id], file)

    shared = read_shared_collection(file)
    with CollectionStore(tmp_path / "pc.sqlite3") as pc:
        imported = pc.import_personal_accounts(shared.accounts, set(), shared.skin_sets)[0]
        assert imported.id == original.id and imported.type == AccountType.PERSONAL
        assert pc.champion_owned(imported.id, 103)
        assert pc.skin_status(imported.id, 103001) == SkinStatus.CRAFTABLE
        assert pc.skin_sets.list_sets()[0].name == "Example"
        assert not pc.friend_collections()
        changed = SharedAccount(original.id, "Updated", {}, {103001: SkinStatus.OWNED})
        assert pc.import_personal_accounts([changed], set()) == []
        assert pc.skin_status(imported.id, 103001) == SkinStatus.CRAFTABLE
        pc.import_personal_accounts([changed], {original.id})
        assert pc.skin_status(imported.id, 103001) == SkinStatus.OWNED
        assert not pc.champion_owned(imported.id, 103)
        pc.set_selected_account(imported.id)
        other = pc.create_account("Other")
        pc.remove_personal_account(imported.id)
        assert pc.get_account(imported.id) is None
        assert pc.last_selected_account_id() is None
        assert pc.get_account(other.id) == other
        assert pc.skin_sets.list_sets()
        assert pc.collection_records(imported.id) == ({}, {})


def test_personal_import_cannot_overwrite_friend(tmp_path):
    with CollectionStore(tmp_path / "db.sqlite3") as store:
        friend = store.create_account("Friend", AccountType.FRIEND)
        records = [SharedAccount("new", "New", {}, {}), SharedAccount(friend.id, "Bad", {}, {})]
        with pytest.raises(ValueError):
            store.import_personal_accounts(records, {friend.id})
        assert store.get_account("new") is None
        with pytest.raises(ValueError):
            store.remove_personal_account(friend.id)
        assert store.get_account(friend.id) == friend


def test_import_destination_and_remove_menu(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(ChampionGallery, "load", lambda *args: None)
    file = tmp_path / "collection.json"
    with CollectionStore(tmp_path / "laptop.sqlite3") as source:
        original = source.create_account("Laptop Main")
        source.set_skin_status(original.id, 22011, SkinStatus.OWNED)
        export_collections(source, [original.id], file)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(file), ""))
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: pytest.fail(str(args)))
    with CollectionStore(tmp_path / "pc.sqlite3") as store:
        window = MainWindow(store)
        monkeypatch.setattr(window, "_choose_import_destination", lambda: None)
        window.import_collection()
        assert not store.list_accounts()
        monkeypatch.setattr(window, "_choose_import_destination", lambda: AccountType.PERSONAL)
        window.import_collection()
        assert window.selected_account.id == original.id
        assert window.remove_account_action.isEnabled()
        monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
        window.remove_account_action.trigger()
        assert store.get_account(original.id)
        monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
        window.remove_account_action.trigger()
        assert not store.list_accounts()
        assert not window.remove_account_action.isEnabled()
        window.close()
