"""Game catalog records, independent of Qt and account collections."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Champion:
    id: int
    key: str
    name: str
    icon: str


@dataclass(frozen=True)
class Skin:
    id: int
    num: int
    name: str
    parent_skin: int | None = None


def skin_display_name(champion: Champion, skin: Skin) -> str:
    return f"Classic {champion.name}" if skin.name == "default" else skin.name


def split_skins_and_chromas(skins: list[Skin]) -> tuple[list[Skin], dict[int, list[Skin]]]:
    """Group linked chromas by their parent skin's number."""
    roots = {skin.num for skin in skins if skin.parent_skin is None}
    visible = []
    chromas: dict[int, list[Skin]] = {}
    for skin in skins:
        if skin.parent_skin is not None and skin.parent_skin in roots:
            chromas.setdefault(skin.parent_skin, []).append(skin)
        else:
            # Keep entries with missing parents visible.
            visible.append(skin)
    return visible, chromas
