"""Display-only chroma metadata and swatches."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import httpx
from PySide6.QtCore import QRect, QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from app.gui.chroma_swatches import ChromaCircle, ChromaSwatches, paint_swatch, swatch_layout
from app.gui.champion_view import ChampionView
from app.gui.skin_detail import SkinDetail
from app.models.catalog import Champion, Skin
from app.models.chromas import ChromaColor
from app.services.community_dragon import CommunityDragon, skin_chromas
from app.storage.collection_store import CollectionStore

DATA = {"skins": [
    {"id": 103085, "chromas": [
        {"id": 1, "name": "Ruby", "colors": ["#ff0000"]},
        {"id": 2, "name": "Two colors", "colors": ["#00ff00", "#0000ff"]},
        {"id": 3, "colors": ["invalid"]}, None, {"id": 1, "colors": ["#123456"]},
    ], "questSkinInfo": {"tiers": [
        {"id": 103086, "chromas": [{"id": 4, "name": "Tier", "colors": ["#abcdef"]}]}
    ]}},
    {"id": 103000},
]}


def test_parse_parent_ids_colors_and_fallbacks():
    parsed = skin_chromas(DATA)
    assert parsed[103085] == (
        ChromaColor(1, "Ruby", ("#FF0000",)),
        ChromaColor(2, "Two colors", ("#00FF00", "#0000FF")),
        ChromaColor(3, "", ()),
    )
    assert parsed[103086] == (ChromaColor(4, "Tier", ("#ABCDEF",)),)
    assert 103000 not in parsed
    assert skin_chromas(None) == {}


def test_chroma_metadata_reuses_existing_cache(tmp_path):
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=DATA))) as client:
        service = CommunityDragon(tmp_path, client)
        assert service.chromas("16.24.1", 103)[103086][0].name == "Tier"
    def offline(request):
        raise AssertionError("Unexpected network request")
    with httpx.Client(transport=httpx.MockTransport(offline)) as client:
        service = CommunityDragon(tmp_path, client)
        assert service.chromas("16.24.1", 103)[103085][0].name == "Ruby"
        assert service.tiles("16.24.1", 103) == {}


def test_solid_split_and_overflow():
    image = QImage(24, 24, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    paint_swatch(painter, QRectF(1, 1, 22, 22), ChromaColor(1, "", ("#FF0000", "#0000FF")))
    painter.end()
    assert image.pixelColor(7, 7) == QColor("#FF0000")
    assert image.pixelColor(16, 16) == QColor("#0000FF")
    circles, more, _ = swatch_layout(QRect(0, 0, 300, 56), 20)
    assert circles and more
    assert more.right() < 300
    assert swatch_layout(QRect(0, 0, 300, 56), 1)[1] is None


def test_table_and_detail_use_same_parent_colors(tmp_path):
    application = QApplication.instance() or QApplication([])
    chromas = skin_chromas(DATA)
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        account = store.create_account("Main")
        champion = Champion(103, "Ahri", "Ahri", "Ahri.png")
        view = ChampionView(store)
        view.version = "16.24.1"
        view.account_id = account.id
        view.champion = champion
        skin = Skin(103085, 85, "Risen Legend Ahri")
        view._skins_ready(view.request_id, [skin])
        view._chromas_ready("16.24.1", 103, chromas)
        assert view.table.columnCount() == 4
        assert view.name_delegate.chromas[skin.id] == chromas[skin.id]
        detail = SkinDetail(store)
        detail.champion = champion
        detail.skin = skin
        detail.version = "16.24.1"
        detail._chromas_ready("16.24.1", 103, chromas)
        circles = detail.chromas.findChildren(ChromaCircle)
        assert len(circles) == 3
        assert circles[0].toolTip() == "Ruby"
        assert circles[2].toolTip() == "Chroma 3"
        view.close()
        detail.close()
