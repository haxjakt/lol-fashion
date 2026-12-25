"""Values exchanged with the standalone matching engine."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum

from app.models.collection import Account, SkinStatus


class SetKind(str, Enum):
    CUSTOM = "CUSTOM"
    OFFICIAL = "OFFICIAL"


@dataclass(frozen=True, order=True)
class SetKey:
    """A set ID qualified by its source namespace."""

    kind: SetKind
    id: str


@dataclass(frozen=True)
class MatchSet:
    id: str
    name: str
    kind: SetKind
    skin_ids: frozenset[int]
    champion_ids: Mapping[int, int] = field(default_factory=dict)

    @property
    def key(self) -> SetKey:
        return SetKey(self.kind, self.id)


@dataclass(frozen=True)
class AccountCollection:
    account: Account | None
    skin_statuses: Mapping[int, SkinStatus]


@dataclass(frozen=True)
class MatchSkin:
    skin_id: int
    champion_id: int
    status: SkinStatus
