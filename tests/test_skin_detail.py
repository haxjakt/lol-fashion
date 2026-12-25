"""Check skin detail navigation, artwork fallback and status persistence."""

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.gui import artwork_worker, catalog_worker, skin_worker
from app.gui.main_window import MainWindow
from app.models.catalog import Champion, Skin
from app.models.collection import SkinStatus
from app.services.data_dragon import CatalogError
from app.storage.collection_store import CollectionStore

CHAMPION = Champion(103, "Ahri", "Ahri", "Ahri.png")
SKIN = Skin(103001, 1, "Example Skin")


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


def install_dragon(monkeypatch, artwork):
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
            return [Skin(103000, 0, "default"), SKIN]

        def skin_splash(self, champion, skin):
            if isinstance(artwork, Exception):
                raise artwork
            return artwork

    for module in (catalog_worker, skin_worker, artwork_worker):
        monkeypatch.setattr(module, "DataDragon", FakeDragon)


def open_skin(application, window):
    wait_until(application, lambda: CHAMPION.id in window.gallery.cards)
    QTest.mouseClick(window.gallery.cards[CHAMPION.id], Qt.MouseButton.LeftButton)
    table = window.champion_view.table
    wait_until(application, lambda: table.rowCount() == 2)
    item = table.item(1, 0)
    QTest.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=table.visualItemRect(item).center())
    assert window.pages.currentWidget() is window.skin_detail


def test_artwork_status_and_breadcrumbs(application, tmp_path, monkeypatch):
    image = QImage(320, 180, QImage.Format.Format_RGB32)
    image.fill(0xFF336699)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "PNG")
    install_dragon(monkeypatch, bytes(buffer.data()))
    path = tmp_path / "collections.sqlite3"
    with CollectionStore(path) as store:
        account = store.create_account("Main")
        window = MainWindow(store)
        window.show()
        open_skin(application, window)
        detail = window.skin_detail
        wait_until(application, lambda: not detail.artwork.original.isNull())
        assert window.account_crumb.text() == "Main"
        assert window.champion_crumb.text() == "Ahri"
        assert window.account_title.text() == "Example Skin"
        detail.status.setCurrentIndex(detail.status.findData(SkinStatus.OWNED.value))
        assert store.skin_status(account.id, SKIN.id) == SkinStatus.OWNED
        window.champion_crumb.click()
        assert window.pages.currentWidget() is window.champion_view
        assert window.champion_view.table.cellWidget(1, 1).currentData() == SkinStatus.OWNED.value
        window.account_crumb.click()
        assert window.pages.currentWidget() is window.gallery
        window.close()

    with CollectionStore(path) as store:
        assert store.skin_status(account.id, SKIN.id) == SkinStatus.OWNED


def test_missing_artwork_keeps_status_editable_and_ignores_stale_results(
    application, tmp_path, monkeypatch
):
    install_dragon(monkeypatch, CatalogError("offline"))
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        account = store.create_account("Main")
        window = MainWindow(store)
        window.show()
        open_skin(application, window)
        detail = window.skin_detail
        wait_until(application, lambda: not detail.retry.isHidden())
        assert detail.artwork.text() == "Artwork unavailable"
        detail.status.setCurrentIndex(detail.status.findData(SkinStatus.CRAFTABLE.value))
        assert store.skin_status(account.id, SKIN.id) == SkinStatus.CRAFTABLE
        request = detail.request_id
        window.champion_crumb.click()
        detail._artwork_ready(request, b"old result")
        assert detail.artwork.original.isNull()
        window.close()
