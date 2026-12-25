"""Exercise gallery navigation and worker results without network access."""

import os
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QImage, QResizeEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.gui import catalog_worker, skin_worker
from app.gui.main_window import MainWindow
from app.models.catalog import Champion, Skin
from app.models.collection import SkinStatus
from app.services.data_dragon import CatalogError
from app.storage.collection_store import CollectionStore

CHAMPIONS = [
    Champion(103, "Ahri", "Ahri", "Ahri.png"),
    Champion(22, "Ashe", "Ashe", "Ashe.png"),
]


@pytest.fixture(scope="module")
def application():
    return QApplication.instance() or QApplication([])


def wait_for_load(application, gallery):
    deadline = time.monotonic() + 5
    while gallery.loading and time.monotonic() < deadline:
        application.processEvents()
        time.sleep(0.005)
    application.processEvents()
    assert not gallery.loading


def fake_dragon(monkeypatch, application, champions=CHAMPIONS):
    image = QImage(32, 32, QImage.Format.Format_RGB32)
    image.fill(0xFF336699)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "PNG")
    png = bytes(buffer.data())
    main_thread = threading.get_ident()
    calls = []

    class FakeDragon:
        last_refresh_failed = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def catalog(self, refresh=False):
            calls.append((threading.get_ident(), refresh))
            return "16.1.1", champions

        def champion_icon(self, version, champion):
            return png

        def skins(self, version, champion):
            return [Skin(champion.id * 1000, 0, "default"), Skin(champion.id * 1000 + 1, 1, "Variant")]

    monkeypatch.setattr(catalog_worker, "DataDragon", FakeDragon)
    monkeypatch.setattr(skin_worker, "DataDragon", FakeDragon)
    return calls, main_thread


def test_gallery_search_read_only_ownership_and_account_switch(application, tmp_path, monkeypatch):
    calls, main_thread = fake_dragon(monkeypatch, application)
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        first = store.create_account("Main")
        second = store.create_account("Alt")
        store.set_champion_owned(first.id, 103, True)
        store.set_champion_owned(second.id, 22, True)
        window = MainWindow(store)
        window.show()
        wait_for_load(application, window.gallery)
        assert calls and calls[0][0] != main_thread
        assert set(window.gallery.cards) == {103, 22}
        assert not window.gallery.cards[103].icon.pixmap().isNull()

        window.gallery.search.setText("ahri")
        assert not window.gallery.cards[103].isHidden()
        assert window.gallery.cards[22].isHidden()
        window.gallery.search.clear()

        def select(account):
            for row in range(window.account_list.count()):
                item = window.account_list.item(row)
                if item.data(256) == account.id:
                    window.account_list.setCurrentRow(row)
                    return
            raise AssertionError("Account not found")

        select(first)
        QTest.mouseClick(window.gallery.cards[103], Qt.MouseButton.LeftButton)
        assert store.champion_owned(first.id, 103)
        assert window.gallery.cards[103].property("collectionState") == "owned"
        assert window.pages.currentWidget() is window.champion_view
        window.account_crumb.click()
        select(second)
        assert window.gallery.cards[103].property("collectionState") == "unowned"
        QTest.mouseClick(window.gallery.cards[22], Qt.MouseButton.LeftButton)
        assert store.champion_owned(second.id, 22)
        window.account_crumb.click()
        QTest.mouseClick(window.gallery.cards[103], Qt.MouseButton.LeftButton)
        assert not store.champion_owned(second.id, 103)
        window.account_crumb.click()
        select(first)
        assert window.gallery.cards[103].property("collectionState") == "owned"
        assert window.gallery.cards[22].property("collectionState") == "unowned"
        QTest.mouseClick(window.gallery.cards[103], Qt.MouseButton.LeftButton)
        assert store.champion_owned(first.id, 103)
        window.account_crumb.click()
        window.gallery.refresh_button.click()
        wait_for_load(application, window.gallery)
        assert calls[-1][1] is True
        window.close()


def test_failed_load_can_be_retried(application, tmp_path, monkeypatch):
    class FailingDragon:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def catalog(self, refresh=False):
            raise CatalogError("offline")

    monkeypatch.setattr(catalog_worker, "DataDragon", FailingDragon)
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        store.create_account("Main")
        window = MainWindow(store)
        wait_for_load(application, window.gallery)
        assert "offline" in window.gallery.message.text()
        assert window.gallery.refresh_button.isEnabled()
        fake_dragon(monkeypatch, application)
        window.gallery.refresh_button.click()
        wait_for_load(application, window.gallery)
        assert len(window.gallery.cards) == 2
        window.close()


def test_refresh_keeps_columns_and_resize_reflows(application, tmp_path, monkeypatch):
    champions = [
        Champion(i, f"C{i}", f"Champion {i:02}", f"C{i}.png") for i in range(40)
    ]
    fake_dragon(monkeypatch, application, champions)
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        store.create_account("Main")
        window = MainWindow(store)
        window.resize(1000, 650)
        window.show()
        wait_for_load(application, window.gallery)
        application.processEvents()
        columns = window.gallery._columns
        # Qt styles and scrollbar widths differ between Windows and Linux.
        assert 1 < columns < len(window.gallery.cards)

        window.gallery.refresh_button.click()
        wait_for_load(application, window.gallery)
        application.processEvents()
        assert window.gallery._columns == columns
        first_card_in_second_row = list(window.gallery.cards.values())[columns]
        position = window.gallery.grid.getItemPosition(
            window.gallery.grid.indexOf(first_card_in_second_row)
        )
        assert position[:2] == (1, 0)

        # Headless window managers may clamp or ignore top-level resizes.
        # Supply a narrower viewport width and exercise the resize event path.
        scroll = window.gallery.scroll
        narrower_width = max(1, scroll.width() - 300)
        monkeypatch.setattr(scroll, "width", lambda: narrower_width)
        application.sendEvent(
            scroll, QResizeEvent(QSize(narrower_width, scroll.height()), scroll.size())
        )
        deadline = time.monotonic() + 5
        while window.gallery._columns >= columns and time.monotonic() < deadline:
            application.processEvents()
            time.sleep(0.005)
        assert window.gallery._columns < columns
        window.close()
