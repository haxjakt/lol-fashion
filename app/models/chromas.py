"""Display-only chroma metadata from CommunityDragon."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ChromaColor:
    id: int
    name: str
    colors: tuple[str, ...] = ()
