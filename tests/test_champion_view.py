"""Verify champion navigation and skin editing with a temporary collection."""

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.gui import catalog_worker, skin_worker
from app.gui.main_window import MainWindow
from app.models.catalog import Champion, Skin
from app.models.collection import SkinStatus
from app.services.data_dragon import CatalogError
from app.storage.collection_store import CollectionStore

AHRI = Champion(103, "Ahri", "Ahri", "Ahri.png")
SKINS = [
    Skin(103000, 0, "default"),
    Skin(103001, 1, "Example Skin"),
    Skin(103010, 10, "Blue", parent_skin=1),
    Skin(103011, 11, "Red", parent_skin=1),
]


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


def install_fake_dragon(monkeypatch):
    class FakeDragon:
        last_refresh_failed = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def catalog(self, refresh=False):
            return "16.1.1", [AHRI]

        def champion_icon(self, version, champion):
            return b""

        def skins(self, version, champion):
            return SKINS

    monkeypatch.setattr(catalog_worker, "DataDragon", FakeDragon)
    monkeypatch.setattr(skin_worker, "DataDragon", FakeDragon)


def test_edit_status_and_navigate_between_accounts(application, tmp_path, monkeypatch):
    install_fake_dragon(monkeypatch)
    path = tmp_path / "collections.sqlite3"
    with CollectionStore(path) as store:
        first = store.create_account("Main")
        second = store.create_account("Alt")
        store.set_skin_status(first.id, 103010, SkinStatus.OWNED)
        store.set_skin_status(first.id, 103011, SkinStatus.CRAFTABLE)
        store.set_selected_account(first.id)
        window = MainWindow(store)
        window.show()
        wait_until(application, lambda: AHRI.id in window.gallery.cards)
        QTest.mouseClick(window.gallery.cards[AHRI.id], Qt.MouseButton.LeftButton)
        view = window.champion_view
        wait_until(application, lambda: view.table.rowCount() == 2)
        assert window.pages.currentWidget() is view
        assert window.account_crumb.text() == "Main"
        assert window.account_title.text() == "Ahri"
        assert view.table.item(0, 0).text() == "Classic Ahri"
        assert view.table.item(0, 2).text() == "—"
        assert view.table.columnCount() == 4
        assert view.table.horizontalHeaderItem(2).text() == "Skin Sets"

        view.owned.setChecked(True)
        combo = view.table.cellWidget(0, 1)
        assert combo.currentData() == SkinStatus.OWNED.value
        assert store.skin_status(first.id, SKINS[0].id) == SkinStatus.OWNED
        combo.setCurrentIndex(combo.findData(SkinStatus.CRAFTABLE.value))
        assert store.champion_owned(first.id, AHRI.id)
        assert store.skin_status(first.id, SKINS[0].id) == SkinStatus.CRAFTABLE
        assert combo.property("collectionState") == "craftable"

        window.account_crumb.click()
        assert window.pages.currentWidget() is window.gallery
        assert window.gallery.cards[AHRI.id].property("collectionState") == "owned"
        for row in range(window.account_list.count()):
            if window.account_list.item(row).data(Qt.ItemDataRole.UserRole) == second.id:
                window.account_list.setCurrentRow(row)
                break
        QTest.mouseClick(window.gallery.cards[AHRI.id], Qt.MouseButton.LeftButton)
        wait_until(application, lambda: view.table.rowCount() == 2)
        assert not view.owned.isChecked()
        assert view.table.cellWidget(0, 1).currentData() == SkinStatus.NOT_OWNED.value
        window.close()

    with CollectionStore(path) as store:
        assert store.champion_owned(first.id, AHRI.id)
        assert store.skin_status(first.id, SKINS[0].id) == SkinStatus.CRAFTABLE
        assert store.skin_status(second.id, SKINS[0].id) == SkinStatus.NOT_OWNED


def test_stale_results_are_ignored_and_load_can_retry(application, tmp_path, monkeypatch):
    install_fake_dragon(monkeypatch)
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        account = store.create_account("Main")
        window = MainWindow(store)
        window.show()
        wait_until(application, lambda: AHRI.id in window.gallery.cards)
        QTest.mouseClick(window.gallery.cards[AHRI.id], Qt.MouseButton.LeftButton)
        view = window.champion_view
        old_request = view.request_id
        window.account_crumb.click()
        view._skins_ready(old_request, SKINS)
        assert view.table.rowCount() == 0

        class FailingDragon:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def skins(self, version, champion):
                raise CatalogError("offline")

        monkeypatch.setattr(skin_worker, "DataDragon", FailingDragon)
        QTest.mouseClick(window.gallery.cards[AHRI.id], Qt.MouseButton.LeftButton)
        wait_until(application, lambda: not view.retry.isHidden())
        assert "offline" in view.message.text()
        install_fake_dragon(monkeypatch)
        view.retry.click()
        wait_until(application, lambda: view.table.rowCount() == 2)
        window.close()


def test_unchecking_champion_clears_owned_classic_only(application, tmp_path, monkeypatch):
    install_fake_dragon(monkeypatch)
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        account = store.create_account("Main")
        window = MainWindow(store)
        window.show()
        wait_until(application, lambda: AHRI.id in window.gallery.cards)
        QTest.mouseClick(window.gallery.cards[AHRI.id], Qt.MouseButton.LeftButton)
        view = window.champion_view
        wait_until(application, lambda: view.table.rowCount() == 2)
        view.owned.setChecked(True)
        view.owned.setChecked(False)
        assert not store.champion_owned(account.id, AHRI.id)
        assert store.skin_status(account.id, 103000) == SkinStatus.NOT_OWNED
        assert view.table.cellWidget(0, 1).currentData() == SkinStatus.NOT_OWNED.value
        window.close()


def test_breadcrumb_preserves_gallery_scroll_position(application, tmp_path, monkeypatch):
    champions = [Champion(i, f"C{i}", f"Champion {i:02}", f"C{i}.png") for i in range(60)]

    class FakeDragon:
        last_refresh_failed = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def catalog(self, refresh=False):
            return "16.1.1", champions

        def champion_icon(self, version, champion):
            return b""

        def skins(self, version, champion):
            return [Skin(champion.id * 1000, 0, "default")]

    monkeypatch.setattr(catalog_worker, "DataDragon", FakeDragon)
    monkeypatch.setattr(skin_worker, "DataDragon", FakeDragon)
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        store.create_account("Main")
        window = MainWindow(store)
        window.show()
        wait_until(application, lambda: len(window.gallery.cards) == 60)
        application.processEvents()
        scroll = window.gallery.scroll.verticalScrollBar()
        scroll.setValue(scroll.maximum() // 2)
        application.processEvents()
        position = scroll.value()
        assert 0 < position < scroll.maximum()
        visible_card = next(
            card for card in window.gallery.cards.values()
            if 0 <= card.mapTo(window.gallery.scroll.viewport(), card.rect().center()).y()
            < window.gallery.scroll.viewport().height()
        )
        QTest.mouseClick(visible_card, Qt.MouseButton.LeftButton)
        assert window.pages.currentWidget() is window.champion_view
        window.account_crumb.click()
        application.processEvents()
        application.processEvents()
        assert scroll.value() == position
        window.close()
