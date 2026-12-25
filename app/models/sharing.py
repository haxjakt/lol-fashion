"""Portable collection records for JSON sharing."""

from dataclasses import dataclass

from app.models.collection import SkinStatus
from app.models.skin_sets import SkinSet


@dataclass(frozen=True)
class SharedAccount:
    source_id: str
    display_name: str
    champions: dict[int, bool]
    skins: dict[int, SkinStatus]


@dataclass(frozen=True)
class SharedCollection:
    accounts: list[SharedAccount]
    skin_sets: list[SkinSet]
