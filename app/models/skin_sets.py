"""Custom skin-set definitions."""

from dataclasses import dataclass
from enum import Enum


class SetSource(str, Enum):
    CUSTOM = "CUSTOM"
    COMMUNITY_DRAGON = "COMMUNITY_DRAGON"


@dataclass(frozen=True)
class SetMember:
    champion_id: int
    champion_key: str
    champion_name: str
    skin_id: int
    skin_name: str


@dataclass(frozen=True)
class SkinSet:
    id: str
    name: str
    members: tuple[SetMember, ...] = ()
    source: SetSource = SetSource.CUSTOM
    source_id: int | None = None


@dataclass(frozen=True)
class OfficialSetDefinition:
    source_id: int
    name: str
    members: tuple[SetMember, ...]
