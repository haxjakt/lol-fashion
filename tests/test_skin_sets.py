"""Verify custom set storage, navigation, and sharing."""

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QInputDialog, QLabel, QMessageBox

from app.gui import set_catalog_worker, skin_search_worker, skin_set_admin
from app.gui.champion_view import ChampionView
from app.gui.main_window import MainWindow
from app.gui.set_member_dialog import SetMemberDialog
from app.models.catalog import Champion, Skin
from app.models.collection import SkinStatus
from app.models.skin_sets import SetMember
from app.services.collection_sharing import export_collections, read_shared_collection
from app.storage.collection_store import CollectionStore

AHRI = Champion(103, "Ahri", "Ahri", "Ahri.png")
DIANA = Champion(131, "Diana", "Diana", "Diana.png")
AHRI_SKIN = SetMember(103, "Ahri", "Ahri", 103001, "Example Ahri")
DIANA_SKIN = SetMember(131, "Diana", "Diana", 131001, "Example Diana")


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


def test_merge_sets_copies_unique_members_without_changing_sources(tmp_path):
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        account = store.create_account("Main")
        store.set_skin_status(account.id, AHRI_SKIN.skin_id, SkinStatus.OWNED)
        sets = store.skin_sets
        target = sets.create_set("Arcade")
        heroes = sets.create_set("Arcade: Heroes")
        bosses = sets.create_set("Arcade: Battle Bosses")
        sets.add_member(heroes.id, AHRI_SKIN)
        sets.add_member(bosses.id, AHRI_SKIN)
        sets.add_member(bosses.id, DIANA_SKIN)
        with pytest.raises(ValueError):
            sets.merge_sets(target.id, [heroes.id, "missing"])
        assert not sets.get_set(target.id).members
        with pytest.raises(ValueError):
            sets.merge_sets(target.id, [target.id])
        assert sets.merge_sets(target.id, [heroes.id, bosses.id, heroes.id]) == 2
        assert sets.merge_sets(target.id, [heroes.id, bosses.id]) == 0
        sets.delete_set(heroes.id)
        assert set(sets.get_set(target.id).members) == {AHRI_SKIN, DIANA_SKIN}
        assert len(sets.get_set(bosses.id).members) == 2
        assert store.skin_status(account.id, AHRI_SKIN.skin_id) == SkinStatus.OWNED


def test_editor_import_set_selection(application, tmp_path, monkeypatch):
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        target = store.skin_sets.create_set("Arcade")
        admin = skin_set_admin.SkinSetAdmin(store.skin_sets)
        admin.open_set(target.id)
        assert not admin.import_button.isEnabled()
        source = store.skin_sets.create_set("Arcade: Heroes")
        store.skin_sets.add_member(source.id, AHRI_SKIN)
        admin.open_set(target.id)
        assert admin.import_button.isEnabled()

        class SelectionDialog:
            def __init__(self, title, entries, checked, parent):
                assert entries == [(source.id, source.name)]
                assert not checked

            def layout(self):
                return self

            def insertWidget(self, *args):
                pass

            def exec(self):
                return QDialog.DialogCode.Accepted

            def selected_ids(self):
                return [source.id]

        monkeypatch.setattr(skin_set_admin, "AccountSelectionDialog", SelectionDialog)
        monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
        admin.import_button.click()
        assert store.skin_sets.get_set(target.id).members == (AHRI_SKIN,)
        assert admin.members_table.rowCount() == 1


def test_set_editor_create_add_remove_delete(application, tmp_path, monkeypatch):
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("Moonlight", True))
    choices = iter([QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(QMessageBox, "question", lambda *args: next(choices))

    class MemberDialog:
        member = AHRI_SKIN

        def __init__(self, parent):
            pass

        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(skin_set_admin, "SetMemberDialog", MemberDialog)
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        account = store.create_account("Main")
        store.set_skin_status(account.id, AHRI_SKIN.skin_id, SkinStatus.OWNED)
        window = MainWindow(store)
        window.manage_sets_action.trigger()
        window.set_admin.create_set()
        skin_set = store.skin_sets.list_sets()[0]
        admin = window.set_admin
        assert window.pages.currentWidget() is admin
        assert admin.set_id == skin_set.id
        assert admin.pages.currentIndex() == 1
        admin.add_member()
        assert store.skin_sets.get_set(skin_set.id).members == (AHRI_SKIN,)
        admin.members_table.selectRow(0)
        admin.remove_member()
        assert not store.skin_sets.get_set(skin_set.id).members
        admin.add_member()
        admin.delete_button.click()
        assert store.skin_sets.get_set(skin_set.id) is not None
        admin.delete_button.click()
        assert store.skin_sets.get_set(skin_set.id) is None
        assert store.skin_status(account.id, AHRI_SKIN.skin_id) == SkinStatus.OWNED
        assert admin.pages.currentIndex() == 0
        window.close()


def test_member_dialog_loads_champion_and_skin_choices(application, monkeypatch):
    class FakeDragon:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def catalog(self):
            return "16.1.1", [AHRI, DIANA]

        def skins(self, version, champion):
            skin_id = champion.id * 1000
            return [Skin(skin_id, 0, "default"), Skin(skin_id + 1, 1, "Example " + champion.name),
                    Skin(skin_id + 2, 2, "Chroma", 1)]

    monkeypatch.setattr(set_catalog_worker, "DataDragon", FakeDragon)
    monkeypatch.setattr(skin_search_worker, "DataDragon", FakeDragon)
    dialog = SetMemberDialog()
    wait_until(application, lambda: dialog.skin.count() == 2)
    assert dialog.champion.count() == 2
    dialog.search.setText("diana")
    wait_until(application, lambda: dialog.skin.itemText(0) == "Classic Diana")
    dialog.skin.setCurrentIndex(1)
    dialog._accept_member()
    assert dialog.member == DIANA_SKIN


def test_search_matches_skin_names_and_dropdowns_have_completion(application, monkeypatch):
    class FakeDragon:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def catalog(self):
            return "16.1.1", [AHRI, DIANA]

        def skins(self, version, champion):
            return [Skin(champion.id * 1000, 0, "default"),
                    Skin(champion.id * 1000 + 1, 1, "Example " + champion.name)]

    monkeypatch.setattr(set_catalog_worker, "DataDragon", FakeDragon)
    monkeypatch.setattr(skin_search_worker, "DataDragon", FakeDragon)
    dialog = SetMemberDialog()
    wait_until(application, lambda: dialog.skin.count() == 2)
    assert dialog.champion.completer() is not None
    assert dialog.skin.completer() is not None
    dialog.search.setText("Example Diana")
    wait_until(application, lambda: dialog.skin.currentText() == "Example Diana")
    assert dialog.champion.currentData() == DIANA
    assert dialog.champion.count() == 1
    dialog.skin.setEditText("unknown")
    assert not dialog.buttons.button(dialog.buttons.StandardButton.Ok).isEnabled()
    dialog.reject()


def test_set_labels_and_sharing_preserve_membership(application, tmp_path):
    with CollectionStore(tmp_path / "source.sqlite3") as source:
        account = source.create_account("Main")
        source.set_skin_status(account.id, AHRI_SKIN.skin_id, SkinStatus.OWNED)
        skin_set = source.skin_sets.create_set("Moonlight")
        source.skin_sets.add_member(skin_set.id, AHRI_SKIN)
        source.skin_sets.add_member(skin_set.id, DIANA_SKIN)
        view = ChampionView(source)
        view.account_id = account.id
        view.champion = AHRI
        view._skins_ready(view.request_id, [Skin(103001, 1, "Example Ahri")])
        label = view.table.cellWidget(0, 2).findChild(QLabel, "customSetLabel")
        assert label.text() == "Moonlight"
        export_collections(source, [account.id], tmp_path / "shared.json")

    shared = read_shared_collection(tmp_path / "shared.json")
    assert len(shared.skin_sets) == 1
    assert set(shared.skin_sets[0].members) == {AHRI_SKIN, DIANA_SKIN}
    with CollectionStore(tmp_path / "destination.sqlite3") as destination:
        local = destination.skin_sets.create_set("Moonlight")
        destination.import_accounts(shared.accounts, None, set(), shared.skin_sets)
        sets = destination.skin_sets.list_sets()
        assert len(sets) == 2
        assert destination.skin_sets.get_set(local.id).members == ()
        destination.import_accounts(shared.accounts, None, {account.id}, shared.skin_sets)
        assert len(destination.skin_sets.list_sets()) == 2
