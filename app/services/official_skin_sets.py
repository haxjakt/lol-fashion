"""Build official set definitions from a complete CommunityDragon snapshot."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from app.models.catalog import Champion
from app.models.skin_sets import OfficialSetDefinition, SetMember
from app.services.community_dragon import CommunityDragon


class OfficialSetError(ValueError):
    """The source snapshot is incomplete or invalid."""


def line_names(records: list) -> dict[int, str]:
    names = {}
    for record in records:
        if not isinstance(record, dict):
            continue
        id, name = record.get("id"), record.get("name")
        if type(id) is int and id > 0 and isinstance(name, str) and name.strip():
            names[id] = name.strip()
    return names


def group_skin_lines(names: dict[int, str], champions: list[tuple[Champion, dict]]) -> list[OfficialSetDefinition]:
    """Group actual skin records by every known line ID. Chroma records are excluded."""
    members = defaultdict(dict)
    seen_skins = {}
    for champion, data in champions:
        if (not isinstance(data, dict) or data.get("id") != champion.id
                or not isinstance(data.get("skins"), list) or not data["skins"]):
            raise OfficialSetError(f"Incomplete skin data for {champion.name}.")
        for skin in data["skins"]:
            if not isinstance(skin, dict) or "skinLines" not in skin:
                raise OfficialSetError(f"Missing skin-line metadata for {champion.name}.")
            lines = skin["skinLines"]
            if lines is not None and not isinstance(lines, list):
                raise OfficialSetError(f"Invalid skin-line metadata for {champion.name}.")
            skin_id, name = skin.get("id"), skin.get("name")
            if type(skin_id) is not int or skin_id <= 0 or not isinstance(name, str):
                raise OfficialSetError(f"Invalid skin record for {champion.name}.")
            if skin_id in seen_skins and seen_skins[skin_id] != champion.id:
                raise OfficialSetError(f"Conflicting champion for skin {skin_id}.")
            seen_skins[skin_id] = champion.id
            member = SetMember(champion.id, champion.key, champion.name, skin_id,
                               f"Classic {champion.name}" if skin.get("isBase") else name)
            for line in lines or ():
                line_id = line.get("id") if isinstance(line, dict) else None
                if type(line_id) is int and line_id in names:
                    members[line_id][skin_id] = member
    return [
        OfficialSetDefinition(id, names[id], tuple(group[key] for key in sorted(group)))
        for id, group in sorted(members.items()) if group
    ]


def fetch_official_sets(version: str, champions: list[Champion], *, refresh: bool = False) -> list[OfficialSetDefinition]:
    """Fetch a full snapshot before allowing any database updates."""
    if not champions:
        raise OfficialSetError("The champion catalog is empty.")
    dragon = CommunityDragon()
    try:
        names = line_names(dragon.skin_lines(version, refresh=refresh))
        if not names:
            raise OfficialSetError("Skin-line definitions are unavailable.")
        snapshots = []
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = {pool.submit(dragon.champion_data, version, c.id, refresh=refresh): c for c in champions}
            try:
                for future in as_completed(futures):
                    champion = futures[future]
                    data = future.result()
                    if not data:
                        raise OfficialSetError(f"CommunityDragon data unavailable for {champion.name}.")
                    snapshots.append((champion, data))
            except Exception:
                for future in futures:
                    future.cancel()
                raise
        definitions = group_skin_lines(names, snapshots)
        if not definitions:
            raise OfficialSetError("No recognized skin lines were found.")
        return definitions
    finally:
        dragon.close()
