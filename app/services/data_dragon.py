"""Synchronous Data Dragon catalog access with a versioned disk cache.

Call these methods from a worker when connecting them to the GUI.
"""

import json
import logging
import re
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx

from app.models.catalog import Champion, Skin

BASE_URL = "https://ddragon.leagueoflegends.com"
DEFAULT_CACHE = Path(__file__).resolve().parents[2] / "cache" / "data_dragon"
logger = logging.getLogger(__name__)


class CatalogError(Exception):
    """The catalog or an asset could not be retrieved or read."""


def _version(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"\d+\.\d+\.\d+", value):
        raise CatalogError("Data Dragon returned an invalid version.")
    return value


def _key(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_]+", value):
        raise CatalogError("Invalid champion key.")
    return value


def _champions(data: Any) -> list[Champion]:
    try:
        records = data["data"]
        if not isinstance(records, dict) or not records:
            raise ValueError
        return [
            Champion(int(item["key"]), _key(item["id"]), item["name"], item["image"]["full"])
            for item in records.values()
        ]
    except (KeyError, TypeError, ValueError) as error:
        raise CatalogError("Invalid champion catalog.") from error


def _skins(data: Any, champion: Champion) -> list[Skin]:
    try:
        return [
            Skin(
                int(item["id"]),
                int(item["num"]),
                item["name"],
                int(item["parentSkin"]) if item.get("parentSkin") is not None else None,
            )
            for item in data["data"][champion.key]["skins"]
        ]
    except (KeyError, TypeError, ValueError) as error:
        raise CatalogError("Invalid champion skin data.") from error


class DataDragon:
    """Fetch public catalog data on demand; cache by patch version."""

    def __init__(self, cache_dir: Path = DEFAULT_CACHE, client: httpx.Client | None = None):
        self.cache_dir = cache_dir
        self.client = client if client is not None else httpx.Client(timeout=15)
        self._owns_client = client is None
        self.last_refresh_failed = False

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def __enter__(self) -> "DataDragon":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _get(self, url: str) -> httpx.Response:
        try:
            response = self.client.get(url)
            response.raise_for_status()
            return response
        except httpx.HTTPError as error:
            raise CatalogError(f"Could not download Data Dragon data: {error}") from error

    def _json(self, url: str) -> Any:
        try:
            return self._get(url).json()
        except ValueError as error:
            raise CatalogError("Data Dragon returned invalid JSON.") from error

    def _read_json(self, path: Path) -> Any:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeError) as error:
            raise CatalogError(f"Could not read cached data at {path}.") from error

    def _write(self, path: Path, content: bytes) -> None:
        temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_bytes(content)
            temporary.replace(path)
        except OSError as error:
            logger.warning("Could not cache %s: %s", path, error)
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    def _write_json(self, path: Path, data: Any) -> None:
        self._write(path, json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def latest_version(self) -> str:
        """Retrieve the newest available Data Dragon version."""
        versions = self._json(f"{BASE_URL}/api/versions.json")
        if not isinstance(versions, list) or not versions:
            raise CatalogError("Data Dragon returned no versions.")
        return _version(versions[0])

    def catalog(self, refresh: bool = False) -> tuple[str, list[Champion]]:
        """Load the last cached catalog, or refresh it with an offline fallback."""
        self.last_refresh_failed = False
        manifest = self.cache_dir / "current.json"

        def cached() -> tuple[str, list[Champion]]:
            version = _version(self._read_json(manifest))
            data = self._read_json(self.cache_dir / version / "champions.json")
            return version, _champions(data)

        if not refresh:
            try:
                return cached()
            except CatalogError:
                pass

        try:
            version = self.latest_version()
            data = self._json(f"{BASE_URL}/cdn/{version}/data/en_US/champion.json")
            champions = _champions(data)
            self._write_json(self.cache_dir / version / "champions.json", data)
            self._write_json(manifest, version)
            return version, champions
        except CatalogError as error:
            try:
                result = cached()
            except CatalogError:
                raise error
            self.last_refresh_failed = True
            logger.warning("Catalog refresh failed; using the cached catalog.")
            return result

    def skins(self, version: str, champion: Champion) -> list[Skin]:
        version, key = _version(version), _key(champion.key)
        path = self.cache_dir / version / "champions" / f"{key}.json"
        try:
            return _skins(self._read_json(path), champion)
        except CatalogError:
            pass
        data = self._json(f"{BASE_URL}/cdn/{version}/data/en_US/champion/{key}.json")
        skins = _skins(data, champion)
        self._write_json(path, data)
        return skins

    def _asset(self, url: str, path: Path) -> bytes:
        try:
            return path.read_bytes()
        except OSError:
            content = self._get(url).content
            self._write(path, content)
            return content

    def champion_icon(self, version: str, champion: Champion) -> bytes:
        version = _version(version)
        filename = champion.icon
        if not isinstance(filename, str) or not re.fullmatch(r"[A-Za-z0-9_]+\.png", filename):
            raise CatalogError("Invalid champion icon filename.")
        return self._asset(
            f"{BASE_URL}/cdn/{version}/img/champion/{filename}",
            self.cache_dir / version / "icons" / filename,
        )

    def skin_splash(self, champion: Champion, skin: Skin) -> bytes:
        key = _key(champion.key)
        filename = f"{key}_{skin.num}.jpg"
        return self._asset(
            f"{BASE_URL}/cdn/img/champion/splash/{filename}",
            self.cache_dir / "splashes" / filename,
        )

    def skin_loading(self, version: str, champion: Champion, skin: Skin) -> bytes:
        """Load the selected skin's loading-screen portrait."""
        version, key = _version(version), _key(champion.key)
        if type(skin.num) is not int or skin.num < 0:
            raise CatalogError("Invalid skin number.")
        filename = f"{key}_{skin.num}.jpg"
        return self._asset(
            f"{BASE_URL}/cdn/img/champion/loading/{filename}",
            self.cache_dir / version / "loading" / filename,
        )
