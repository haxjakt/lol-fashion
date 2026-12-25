"""Account and collection values stored independently of the game catalog."""

from dataclasses import dataclass
from enum import Enum


class AccountType(str, Enum):
    PERSONAL = "PERSONAL"
    FRIEND = "FRIEND"


class SkinStatus(str, Enum):
    NOT_OWNED = "NOT_OWNED"
    OWNED = "OWNED"
    CRAFTABLE = "CRAFTABLE"


@dataclass(frozen=True)
class Account:
    id: str
    display_name: str
    type: AccountType
