"""CommunityDragon skin tiles, cached separately from the primary catalog."""

import json
import re
from threading import Lock
from pathlib import Path
from uuid import uuid4

import httpx

from app.models.chromas import ChromaColor

BASE_URL = "https://raw.communitydragon.org"
DEFAULT_CACHE = Path(__file__).resolve().parents[2] / "cache" / "community_dragon"


def patch_version(version: str) -> str:
    """Map a Data Dragon release to its CommunityDragon patch directory."""
    if version == "latest":
        return "latest"
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Invalid catalog version")
    return ".".join(version.split(".")[:2])


def cached_catalog_version() -> str | None:
    """Use the last locally cached primary catalog when no gallery is open."""
    manifest = Path(__file__).resolve().parents[2] / "cache" / "data_dragon" / "current.json"
    try:
        version = json.loads(manifest.read_bytes())
        patch_version(version)
        return version
    except (OSError, ValueError):
        return None


def asset_url(patch: str, tile_path: object) -> str | None:
    """Resolve the documented /lol-game-data/assets/ mapping."""
    prefix = "/lol-game-data/assets/"
    if not isinstance(tile_path, str) or not tile_path.lower().startswith(prefix):
        return None
    relative = tile_path[len(prefix):]
    if not relative or any(part in ("", ".", "..") for part in relative.split("/")):
        return None
    if not re.fullmatch(r"[A-Za-z0-9_./ -]+", relative):
        return None
    return (f"{BASE_URL}/{patch}/plugins/rcp-be-lol-game-data/global/default/"
            + relative.lower().replace(" ", "%20"))


def skin_tiles(data: object) -> dict[int, str]:
    """Read skin and tier tiles by catalog skin ID, preferring top-level records."""
    if not isinstance(data, dict) or not isinstance(data.get("skins"), list):
        return {}
    result = {}
    for skin in data["skins"]:
        if not isinstance(skin, dict):
            continue
        skin_id, path = skin.get("id"), skin.get("tilePath")
        if type(skin_id) is int and isinstance(path, str) and path:
            result[skin_id] = path
    for skin in data["skins"]:
        if not isinstance(skin, dict):
            continue
        quest = skin.get("questSkinInfo")
        if not isinstance(quest, dict) or not isinstance(quest.get("tiers"), list):
            continue
        for tier in quest["tiers"]:
            if not isinstance(tier, dict):
                continue
            skin_id, path = tier.get("id"), tier.get("tilePath")
            if type(skin_id) is int and isinstance(path, str) and path:
                result.setdefault(skin_id, path)
    return result


def skin_chromas(data: object) -> dict[int, tuple[ChromaColor, ...]]:
    """Associate display colors with their parent skin, including tiered skins."""
    if not isinstance(data, dict) or not isinstance(data.get("skins"), list):
        return {}
    skins = [skin for skin in data["skins"] if isinstance(skin, dict)]
    tiers = []
    for skin in skins:
        quest = skin.get("questSkinInfo")
        if isinstance(quest, dict) and isinstance(quest.get("tiers"), list):
            tiers.extend(t for t in quest["tiers"] if isinstance(t, dict))
    result = {}
    for skin in [*skins, *tiers]:
        skin_id = skin.get("id")
        if type(skin_id) is not int or skin_id <= 0 or skin_id in result:
            continue
        records = skin.get("chromas")
        if not isinstance(records, list):
            continue
        chromas = []
        seen = set()
        for record in records:
            if not isinstance(record, dict):
                continue
            chroma_id = record.get("id")
            if type(chroma_id) is not int or chroma_id <= 0 or chroma_id in seen:
                continue
            seen.add(chroma_id)
            raw = record.get("colors")
            colors = tuple(c.upper() for c in raw if isinstance(c, str)
                           and re.fullmatch(r"#[0-9a-fA-F]{6}", c))[:2] if isinstance(raw, list) else ()
            name = record.get("name")
            chromas.append(ChromaColor(chroma_id, name if isinstance(name, str) else "", colors))
        result[skin_id] = tuple(chromas)
    return result


_cache_locks: dict[Path, Lock] = {}
_cache_locks_guard = Lock()


class CommunityDragon:
    """Synchronous disk-backed access. Call from a worker thread."""

    def __init__(self, cache_dir: Path = DEFAULT_CACHE, client: httpx.Client | None = None):
        self.cache_dir = cache_dir
        self.client = client if client is not None else httpx.Client(timeout=12)
        self._owns_client = client is None

    def close(self):
        if self._owns_client:
            self.client.close()

    def _write(self, path: Path, content: bytes):
        temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_bytes(content)
            temporary.replace(path)
        except OSError:
            pass
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    def _download(self, url: str) -> bytes:
        response = self.client.get(url)
        response.raise_for_status()
        return response.content

    def champion_data(self, version: str, champion_id: int, *, refresh: bool = False) -> dict:
        patch = patch_version(version)
        if type(champion_id) is not int or champion_id <= 0:
            return {}
        path = self.cache_dir / patch / "champions" / f"{champion_id}.json"
        with _cache_locks_guard:
            lock = _cache_locks.setdefault(path, Lock())
        with lock:
            if not refresh:
                try:
                    data = json.loads(path.read_bytes())
                    if isinstance(data, dict) and isinstance(data.get("skins"), list):
                        return data
                except (OSError, ValueError):
                    pass
            try:
                content = self._download(
                    f"{BASE_URL}/{patch}/plugins/rcp-be-lol-game-data/global/default/v1/champions/{champion_id}.json"
                )
                data = json.loads(content)
                if isinstance(data, dict) and isinstance(data.get("skins"), list):
                    self._write(path, content)
                    return data
            except (httpx.HTTPError, ValueError):
                pass
        return {}

    def skin_lines(self, version: str, *, refresh: bool = False) -> list:
        """Load the skin-line name definitions for the same patch as champion data."""
        patch = patch_version(version)
        path = self.cache_dir / patch / "skinlines.json"
        if not refresh:
            try:
                data = json.loads(path.read_bytes())
                if isinstance(data, list) and data:
                    return data
            except (OSError, ValueError):
                pass
        try:
            content = self._download(
                f"{BASE_URL}/{patch}/plugins/rcp-be-lol-game-data/global/default/v1/skinlines.json"
            )
            data = json.loads(content)
            if isinstance(data, list) and data:
                self._write(path, content)
                return data
        except (httpx.HTTPError, ValueError):
            pass
        return []

    def tiles(self, version: str, champion_id: int) -> dict[int, str]:
        return skin_tiles(self.champion_data(version, champion_id))

    def chromas(self, version: str, champion_id: int) -> dict[int, tuple[ChromaColor, ...]]:
        return skin_chromas(self.champion_data(version, champion_id))

    def thumbnail(self, version: str, skin_id: int, tile_path: str | None) -> bytes | None:
        patch = patch_version(version)
        if type(skin_id) is not int or skin_id <= 0:
            return None
        path = self.cache_dir / patch / "tiles" / f"{skin_id}.image"
        try:
            return path.read_bytes()
        except OSError:
            pass
        url = asset_url(patch, tile_path)
        if not url:
            return None
        try:
            content = self._download(url)
            if content:
                self._write(path, content)
                return content
        except httpx.HTTPError:
            pass
        return None
