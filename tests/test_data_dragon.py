"""Exercise the catalog service with local HTTP responses only."""

import httpx
import pytest

from app.models.catalog import Champion, Skin
from app.services.data_dragon import CatalogError, DataDragon

VERSION = "16.1.1"
CHAMPION = Champion(103, "Ahri", "Ahri", "Ahri.png")
SKIN = Skin(103000, 0, "default")
CATALOG = {
    "data": {
        "Ahri": {
            "id": "Ahri", "key": "103", "name": "Ahri",
            "image": {"full": "Ahri.png"},
        }
    }
}
DETAIL = {"data": {"Ahri": {"skins": [{"id": "103000", "num": 0, "name": "default"}]}}}


def test_catalog_skins_and_assets_are_reused_offline(tmp_path):
    requests = []

    def respond(request):
        path = request.url.path
        requests.append(path)
        if path == "/api/versions.json":
            return httpx.Response(200, json=[VERSION])
        if path.endswith("/champion.json"):
            return httpx.Response(200, json=CATALOG)
        if path.endswith("/Ahri.json"):
            return httpx.Response(200, json=DETAIL)
        if path.endswith(("/Ahri.png", "/Ahri_0.jpg")):
            return httpx.Response(200, content=b"image")
        raise AssertionError(path)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        service = DataDragon(tmp_path, client)
        assert service.catalog() == (VERSION, [CHAMPION])
        assert service.skins(VERSION, CHAMPION) == [SKIN]
        assert service.champion_icon(VERSION, CHAMPION) == b"image"
        assert service.skin_splash(CHAMPION, SKIN) == b"image"
        assert len(requests) == 5

    def offline(request):
        raise AssertionError(f"Unexpected network request: {request.url}")

    with httpx.Client(transport=httpx.MockTransport(offline)) as client:
        service = DataDragon(tmp_path, client)
        assert service.catalog() == (VERSION, [CHAMPION])
        assert service.skins(VERSION, CHAMPION) == [SKIN]
        assert service.champion_icon(VERSION, CHAMPION) == b"image"
        assert service.skin_splash(CHAMPION, SKIN) == b"image"


def test_failed_refresh_returns_existing_catalog(tmp_path, caplog):
    def respond(request):
        if request.url.path == "/api/versions.json":
            return httpx.Response(200, json=[VERSION])
        return httpx.Response(200, json=CATALOG)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        DataDragon(tmp_path, client).catalog()

    def offline(request):
        raise httpx.ConnectError("offline", request=request)

    with httpx.Client(transport=httpx.MockTransport(offline)) as client:
        service = DataDragon(tmp_path, client)
        assert service.catalog(refresh=True) == (VERSION, [CHAMPION])
        assert service.last_refresh_failed
    assert "using the cached catalog" in caplog.text


@pytest.mark.parametrize("response", [
    httpx.Response(503),
    httpx.Response(200, content=b"not json"),
    httpx.Response(200, json=[]),
    httpx.Response(200, json=["invalid"]),
])
def test_failure_without_cache_raises_catalog_error(tmp_path, response):
    with httpx.Client(transport=httpx.MockTransport(lambda request: response)) as client:
        with pytest.raises(CatalogError):
            DataDragon(tmp_path, client).catalog()


def test_refresh_updates_version_without_removing_old_cache(tmp_path):
    versions = iter([VERSION, "16.2.1"])

    def respond(request):
        if request.url.path == "/api/versions.json":
            return httpx.Response(200, json=[next(versions)])
        return httpx.Response(200, json=CATALOG)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        service = DataDragon(tmp_path, client)
        assert service.catalog()[0] == VERSION
        assert service.catalog(refresh=True)[0] == "16.2.1"
    assert (tmp_path / VERSION / "champions.json").exists()


def test_invalid_skin_response_is_not_cached(tmp_path):
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"data": {}})
    )) as client:
        with pytest.raises(CatalogError, match="skin data"):
            DataDragon(tmp_path, client).skins(VERSION, CHAMPION)
    assert not (tmp_path / VERSION / "champions" / "Ahri.json").exists()


def test_parent_skin_metadata_is_preserved(tmp_path):
    detail = {"data": {"Ahri": {"skins": [
        {"id": "103002", "num": 2, "name": "Variant", "parentSkin": 1}
    ]}}}
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json=detail)
    )) as client:
        assert DataDragon(tmp_path, client).skins(VERSION, CHAMPION) == [
            Skin(103002, 2, "Variant", parent_skin=1)
        ]
