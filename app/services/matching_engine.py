"""Reference-anchored skin matching over an in-memory collection snapshot."""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from itertools import product

from app.models.collection import Account, AccountType, SkinStatus
from app.models.matching import AccountCollection, MatchSet, MatchSkin, SetKey, SetKind
from app.models.skin_sets import SetSource, SkinSet


def _identifier(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a nonempty string.")
    return value


def _number(value: object, label: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{label} must be a positive integer.")
    return value


def _metadata(champions: dict[int, int], skin_id: int, champion_id: int) -> None:
    _number(skin_id, "Skin ID")
    _number(champion_id, "Champion ID")
    previous = champions.setdefault(skin_id, champion_id)
    if previous != champion_id:
        raise ValueError(f"Conflicting champion metadata for skin {skin_id}.")


def _index_sets(
    skin_sets: Sequence[MatchSet], skin_champions: Mapping[int, int] | None = None,
) -> tuple[dict[int, set[SetKey]], dict[int, int]]:
    if not isinstance(skin_sets, Sequence) or isinstance(skin_sets, (str, bytes)):
        raise ValueError("Skin sets must be a sequence.")
    memberships: dict[int, set[SetKey]] = defaultdict(set)
    champions: dict[int, int] = {}
    if skin_champions is not None:
        if not isinstance(skin_champions, Mapping):
            raise ValueError("Skin champion metadata must be a mapping.")
        for skin_id, champion_id in skin_champions.items():
            _metadata(champions, skin_id, champion_id)
    seen: set[SetKey] = set()
    for skin_set in skin_sets:
        if not isinstance(skin_set, MatchSet) or not isinstance(skin_set.kind, SetKind):
            raise ValueError("Invalid skin set or set kind.")
        _identifier(skin_set.id, "Set ID")
        _identifier(skin_set.name, "Set name")
        if skin_set.key in seen:
            raise ValueError(f"Duplicate set ID: {skin_set.key}.")
        seen.add(skin_set.key)
        if not isinstance(skin_set.skin_ids, (set, frozenset)):
            raise ValueError("Set skin IDs must be a set or frozenset.")
        for skin_id in skin_set.skin_ids:
            memberships[_number(skin_id, "Skin ID")].add(skin_set.key)
        if not isinstance(skin_set.champion_ids, Mapping):
            raise ValueError("Set champion metadata must be a mapping.")
        for skin_id, champion_id in skin_set.champion_ids.items():
            if skin_id not in skin_set.skin_ids:
                raise ValueError(f"Metadata for skin {skin_id} is outside its set.")
            _metadata(champions, skin_id, champion_id)
    return memberships, champions


def normalize_custom_sets(sets: Iterable[SkinSet]) -> tuple[MatchSet, ...]:
    """Convert stored custom definitions, retaining champion metadata."""
    normalized = []
    for skin_set in sets:
        champions: dict[int, int] = {}
        for member in skin_set.members:
            _metadata(champions, member.skin_id, member.champion_id)
        normalized.append(MatchSet(
            skin_set.id, skin_set.name, SetKind.CUSTOM, frozenset(champions), champions
        ))
    _index_sets(normalized)
    return tuple(normalized)


def normalize_stored_sets(sets: Iterable[SkinSet]) -> tuple[MatchSet, ...]:
    """Preserve the source distinction when adapting stored sets for matching."""
    normalized = []
    for skin_set in sets:
        champions: dict[int, int] = {}
        for member in skin_set.members:
            _metadata(champions, member.skin_id, member.champion_id)
        kind = SetKind.OFFICIAL if skin_set.source == SetSource.COMMUNITY_DRAGON else SetKind.CUSTOM
        normalized.append(MatchSet(skin_set.id, skin_set.name, kind, frozenset(champions), champions))
    _index_sets(normalized)
    return tuple(normalized)


def _accounts(
    reference: AccountCollection | None, friends: Sequence[AccountCollection],
) -> dict[str, dict[int, SkinStatus]]:
    if reference is None:
        raise ValueError("A reference account is required.")
    if not isinstance(friends, Sequence) or isinstance(friends, (str, bytes)) or not 1 <= len(friends) <= 4:
        raise ValueError("Select between one and four friend accounts.")
    accounts: dict[str, dict[int, SkinStatus]] = {}
    for collection, expected in [(reference, AccountType.PERSONAL), *(
        (friend, AccountType.FRIEND) for friend in friends
    )]:
        if not isinstance(collection, AccountCollection) or not isinstance(collection.account, Account):
            raise ValueError("A valid reference or friend account is required.")
        account = collection.account
        account_id = _identifier(account.id, "Account ID")
        if account.type != expected:
            raise ValueError(f"Account {account_id} must be {expected.value}.")
        if account_id in accounts:
            raise ValueError(f"Duplicate account ID: {account_id}.")
        if not isinstance(collection.skin_statuses, Mapping):
            raise ValueError(f"Skin statuses for {account_id} must be a mapping.")
        statuses = {}
        for skin_id, status in collection.skin_statuses.items():
            _number(skin_id, "Skin ID")
            try:
                statuses[skin_id] = SkinStatus(status)
            except (TypeError, ValueError) as error:
                raise ValueError(f"Invalid skin status for account {account_id}, skin {skin_id}.") from error
        accounts[account_id] = statuses
    return accounts


def find_matches(
    reference: AccountCollection | None,
    friends: Sequence[AccountCollection],
    skin_sets: Sequence[MatchSet],
    *,
    skin_champions: Mapping[int, int] | None = None,
    include_craftable: bool = True,
    complete_only: bool = False,
) -> list[dict[str, MatchSkin]]:
    """Return every distinct reference-anchored mapping sharing at least one set.

    Complete matches cover all selected accounts. Partial matches include the
    reference and at least one friend. No result limit is applied.
    """
    accounts = _accounts(reference, friends)
    memberships, champions = _index_sets(skin_sets, skin_champions)
    assert reference is not None and reference.account is not None
    reference_id = reference.account.id
    friend_ids = sorted(account_id for account_id in accounts if account_id != reference_id)
    eligible = {SkinStatus.OWNED}
    if include_craftable:
        eligible.add(SkinStatus.CRAFTABLE)

    # Index eligible choices by shared set before enumerating combinations.
    by_set: dict[SetKey, dict[str, list[MatchSkin]]] = defaultdict(lambda: defaultdict(list))
    for account_id, statuses in accounts.items():
        for skin_id, status in sorted(statuses.items()):
            if status not in eligible or skin_id not in memberships:
                continue
            if skin_id not in champions:
                raise ValueError(f"Missing champion metadata for eligible skin {skin_id}.")
            choice = MatchSkin(skin_id, champions[skin_id], status)
            for key in memberships[skin_id]:
                by_set[key][account_id].append(choice)

    results: dict[tuple[tuple[str, int], ...], dict[str, MatchSkin]] = {}
    for key in sorted(by_set):
        choices = by_set[key]
        if reference_id not in choices:
            continue
        if complete_only:
            if any(account_id not in choices for account_id in friend_ids):
                continue
            participating = [choices[account_id] for account_id in friend_ids]
        else:
            participating = [[None, *choices.get(account_id, [])] for account_id in friend_ids]
        for reference_skin in choices[reference_id]:
            for friend_skins in product(*participating):
                if not any(skin is not None for skin in friend_skins):
                    continue
                mapping = {reference_id: reference_skin}
                mapping.update(
                    (account_id, skin) for account_id, skin in zip(friend_ids, friend_skins)
                    if skin is not None
                )
                canonical = tuple(sorted((account_id, skin.skin_id) for account_id, skin in mapping.items()))
                if canonical not in results:
                    results[canonical] = dict(sorted(mapping.items()))

    def order(item):
        canonical, mapping = item
        return (
            not is_complete(mapping, accounts),
            -len(mapping),
            sum(skin.status == SkinStatus.CRAFTABLE for skin in mapping.values()),
            canonical,
        )

    return [mapping for _, mapping in sorted(results.items(), key=order)]


def common_set_ids(mapping: Mapping[str, MatchSkin], skin_sets: Sequence[MatchSet]) -> list[SetKey]:
    """Return all namespaced set IDs shared by the assigned skins."""
    memberships, _ = _index_sets(skin_sets)
    common: set[SetKey] | None = None
    for skin in mapping.values():
        keys = memberships.get(skin.skin_id, set())
        common = set(keys) if common is None else common.intersection(keys)
    return sorted(common or ())


def is_complete(mapping: Mapping[str, MatchSkin], selected_account_ids: Iterable[str]) -> bool:
    """Whether the mapping covers exactly the selected accounts."""
    selected = set(selected_account_ids)
    return bool(selected) and set(mapping) == selected


def has_craftable(mapping: Mapping[str, MatchSkin]) -> bool:
    return any(skin.status == SkinStatus.CRAFTABLE for skin in mapping.values())
