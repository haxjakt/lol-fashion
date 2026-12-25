"""Read-only adapter between stored collections and the matching engine."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from app.models.collection import Account, AccountType
from app.models.matching import AccountCollection, MatchSet, MatchSkin, SetKey
from app.models.skin_sets import SetMember
from app.services.matching_engine import find_matches, normalize_stored_sets

if TYPE_CHECKING:
    from app.storage.collection_store import CollectionStore


@dataclass(frozen=True)
class MatchSession:
    reference: AccountCollection
    friends: tuple[AccountCollection, ...]
    sets: tuple[MatchSet, ...]
    members: dict[int, SetMember]


@dataclass(frozen=True)
class MatchRow:
    skins: dict[str, MatchSkin]
    set_keys: tuple[SetKey, ...]


def load_match_session(store: "CollectionStore", reference_id: str, friend_ids: list[str]) -> MatchSession:
    """Snapshot selected accounts and custom sets without changing the store."""
    if not 1 <= len(friend_ids) <= 4 or len(set([reference_id, *friend_ids])) != len(friend_ids) + 1:
        raise ValueError("Select one personal account and one to four distinct friends.")

    def collection(account_id, expected):
        account = store.get_account(account_id)
        if account is None or account.type != expected:
            raise ValueError(f"Selected {expected.value.lower()} account was not found.")
        _, statuses = store.collection_records(account_id)
        return AccountCollection(account, statuses)

    reference = collection(reference_id, AccountType.PERSONAL)
    friends = tuple(collection(id, AccountType.FRIEND) for id in friend_ids)
    custom_sets = store.skin_sets.list_sets()
    sets = normalize_stored_sets(custom_sets)
    members = {member.skin_id: member for skin_set in custom_sets for member in skin_set.members}
    return MatchSession(reference, friends, sets, members)


def match_rows(session: MatchSession) -> list[MatchRow]:
    """Compute results and all common set labels from the same snapshot."""
    matches = find_matches(session.reference, session.friends, session.sets)
    memberships: dict[int, set[SetKey]] = {}
    for skin_set in session.sets:
        for skin_id in skin_set.skin_ids:
            memberships.setdefault(skin_id, set()).add(skin_set.key)
    rows = []
    for mapping in matches:
        common = None
        for skin in mapping.values():
            keys = memberships.get(skin.skin_id, set())
            common = set(keys) if common is None else common & keys
        rows.append(MatchRow(mapping, tuple(sorted(common or ()))))
    return rows
