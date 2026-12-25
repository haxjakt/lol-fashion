"""Check CommunityDragon mapping, caching and thumbnail presentation."""

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import httpx
import pytest
from PySide6.QtCore import QBuffer, QIODevice, QThread, QThreadPool
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QApplication

from app.gui.champion_view import ChampionView
from app.gui.skin_set_admin import SkinSetAdmin
from app.gui.skin_thumbnail import skin_thumbnails
from app.gui import skin_thumbnail
from app.models.catalog import Champion, Skin
from app.models.skin_sets import SetMember
from app.services.community_dragon import CommunityDragon, asset_url, patch_version, skin_tiles
from app.storage.collection_store import CollectionStore

VERSION = "16.1.1"
PATH = "/lol-game-data/assets/ASSETS/Characters/Ahri/Skins/Base/Images/Ahri_Tile.jpg"
CHAMPION = Champion(103, "Ahri", "Ahri", "Ahri.png")


def test_mapping_and_skin_ids():
    assert patch_version(VERSION) == "16.1"
    assert asset_url("16.1", PATH) == (
        "https://raw.communitydragon.org/16.1/plugins/rcp-be-lol-game-data/global/default/"
        "assets/characters/ahri/skins/base/images/ahri_tile.jpg"
    )
    assert asset_url("16.1", None) is None
    assert asset_url("16.1", "/lol-game-data/assets/../other.jpg") is None
    assert skin_tiles({"skins": [
        {"id": 103000, "tilePath": PATH, "chromas": [{"id": 103010, "tilePath": "other"}]},
        {"id": 103001}, None,
    ]}) == {103000: PATH}
    assert skin_tiles(None) == {}
    with pytest.raises(ValueError):
        patch_version("invalid")


def test_tiered_skin_tiles_are_resolved_by_their_own_ids():
    tier_path = "/lol-game-data/assets/ASSETS/Characters/Ahri/Skins/Skin86/Images/ahri_splash_tile_86.jpg"
    data = {"skins": [{
        "id": 103085, "name": "Risen Legend Ahri", "tilePath": PATH,
        "questSkinInfo": {"tiers": [
            {"id": 103085, "tilePath": "tier-path"},
            {"id": 103086, "name": "Immortalized Legend Ahri", "tilePath": tier_path},
            {"id": 103087}, None,
        ]},
    }, {"id": 103097, "questSkinInfo": None}]}
    tiles = skin_tiles(data)
    assert tiles[103085] == PATH
    assert tiles[103086] == tier_path
    assert 103087 not in tiles
    assert asset_url("16.24", tiles[103086]).endswith(
        "/assets/characters/ahri/skins/skin86/images/ahri_splash_tile_86.jpg"
    )


def test_cached_metadata_and_images_work_offline(tmp_path):
    requests = []

    def respond(request):
        requests.append(request.url.path)
        if request.url.path.endswith("/103.json"):
            return httpx.Response(200, json={"skins": [{"id": 103000, "tilePath": PATH}]})
        return httpx.Response(200, content=b"tile")

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        service = CommunityDragon(tmp_path, client)
        tiles = service.tiles(VERSION, 103)
        assert service.thumbnail(VERSION, 103000, tiles[103000]) == b"tile"
        assert len(requests) == 2

    def offline(request):
        raise AssertionError("Unexpected network request")

    with httpx.Client(transport=httpx.MockTransport(offline)) as client:
        service = CommunityDragon(tmp_path, client)
        tiles = service.tiles(VERSION, 103)
        assert service.thumbnail(VERSION, 103000, tiles[103000]) == b"tile"


def test_missing_and_failed_downloads(tmp_path):
    def offline(request):
        raise httpx.ConnectError("offline", request=request)

    with httpx.Client(transport=httpx.MockTransport(offline)) as client:
        service = CommunityDragon(tmp_path, client)
        assert service.tiles(VERSION, 103) == {}
        assert service.thumbnail(VERSION, 103000, None) is None
        assert service.thumbnail(VERSION, 103000, PATH) is None


def test_both_tables_share_thumbnail_and_keep_name_navigation(tmp_path):
    application = QApplication.instance() or QApplication([])
    pixmap = QPixmap(48, 48)
    pixmap.fill(QColor("red"))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.ReadWrite)
    assert pixmap.save(buffer, "PNG")
    content = bytes(buffer.data())
    thumbnails = skin_thumbnails()
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        account = store.create_account("Main")
        skin_set = store.skin_sets.create_set("Example")
        store.skin_sets.add_member(skin_set.id, SetMember(103, "Ahri", "Ahri", 103000, "Classic Ahri"))
        view = ChampionView(store)
        view.account_id = account.id
        view.version = VERSION
        view.champion = CHAMPION
        view._skins_ready(view.request_id, [Skin(103000, 0, "default")])
        admin = SkinSetAdmin(store.skin_sets)
        admin.version = VERSION
        admin.open_set(skin_set.id)
        thumbnails._finished(VERSION, 103000, content)
        assert view.table.item(0, 3).icon().cacheKey() == thumbnails.icon(VERSION, 103000).cacheKey()
        assert admin.members_table.item(0, 2).icon().cacheKey() == thumbnails.icon(VERSION, 103000).cacheKey()
        selected = []
        view.skin_selected.connect(selected.append)
        view._skin_clicked(0, 0)
        assert selected == [Skin(103000, 0, "default")]
        view.close()
        admin.close()


def test_worker_delivers_images_on_gui_thread(monkeypatch):
    application = QApplication.instance() or QApplication([])
    pixmap = QPixmap(48, 48)
    pixmap.fill(QColor("blue"))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.ReadWrite)
    assert pixmap.save(buffer, "PNG")
    content = bytes(buffer.data())
    calls = []

    class FakeCommunityDragon:
        def tiles(self, version, champion_id):
            calls.append(("worker", QThread.currentThread() != application.thread()))
            return {103000: PATH}

        def thumbnail(self, version, skin_id, path):
            assert path == PATH
            return content

        def close(self):
            pass

    monkeypatch.setattr(skin_thumbnail, "CommunityDragon", FakeCommunityDragon)
    thumbnails = skin_thumbnail.SkinThumbnails()
    thumbnails.changed.connect(lambda *args: calls.append(
        ("gui", QThread.currentThread() == application.thread())
    ))
    QThreadPool.globalInstance().start(
        skin_thumbnail._ThumbnailWorker(VERSION, 103, [103000], thumbnails._signals)
    )
    deadline = time.monotonic() + 5
    while len(calls) < 2 and time.monotonic() < deadline:
        application.processEvents()
        time.sleep(0.005)
    assert calls == [("worker", True), ("gui", True)]
    assert thumbnails.icon(VERSION, 103000).cacheKey() != thumbnails.placeholder.cacheKey()
