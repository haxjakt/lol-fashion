"""Standalone matching rules. No Qt, network or database is required."""

from copy import deepcopy
from dataclasses import replace
from random import Random

import pytest

from app.models.collection import Account, AccountType, SkinStatus
from app.models.matching import AccountCollection, MatchSet, MatchSkin, SetKey, SetKind
from app.models.skin_sets import SetMember, SkinSet
from app.services.matching_engine import (
    common_set_ids, find_matches, has_craftable, is_complete, normalize_custom_sets,
)

OWNED = SkinStatus.OWNED
CRAFT = SkinStatus.CRAFTABLE
NO = SkinStatus.NOT_OWNED


def account(id, skins=None, kind=AccountType.FRIEND, name="Same name"):
    return AccountCollection(Account(id, name, kind), skins if skins is not None else {})


def reference(skins=None):
    return account("r", skins, AccountType.PERSONAL)


def group(id, ids, kind=SetKind.CUSTOM, champions=None):
    ids = frozenset(ids)
    return MatchSet(id, id, kind, ids, champions if champions is not None else {i: i + 100 for i in ids})


def pairs(result):
    return tuple((id, skin.skin_id) for id, skin in sorted(result.items()))


def test_owned_complete_and_helpers():
    sets = [group("x", [1, 2])]
    result = find_matches(reference({1: OWNED}), [account("f", {2: OWNED})], sets)
    assert result == [{"f": MatchSkin(2, 102, OWNED), "r": MatchSkin(1, 101, OWNED)}]
    assert is_complete(result[0], ["r", "f"])
    assert not has_craftable(result[0])
    assert common_set_ids(result[0], sets) == [SetKey(SetKind.CUSTOM, "x")]


def test_five_accounts_and_all_partial_subsets():
    friends = [account(f"f{i}", {i + 2: OWNED}) for i in range(4)]
    sets = [group("all", range(1, 6))]
    results = find_matches(reference({1: OWNED}), friends, sets)
    assert len(results) == 15
    assert len(results[0]) == 5
    assert [len(r) for r in results] == sorted((len(r) for r in results), reverse=True)
    assert len(find_matches(reference({1: OWNED}), friends, sets, complete_only=True)) == 1


def test_missing_not_owned_and_champion_ownership_do_not_imply_skin_ownership():
    # The snapshot deliberately has no skin status for the owned champion.
    owned_champions = {101: True}
    assert owned_champions
    assert find_matches(reference({1: OWNED}), [account("f", {2: NO})], [group("x", [1, 2])]) == []
    assert find_matches(reference(), [account("f", {2: OWNED})], [group("x", [1, 2])]) == []


def test_craftable_policy_and_order():
    sets = [group("x", [1, 2, 3])]
    ref = reference({1: OWNED})
    friends = [account("f", {2: CRAFT, 3: OWNED})]
    results = find_matches(ref, friends, sets)
    assert [r["f"].status for r in results] == [OWNED, CRAFT]
    assert has_craftable(results[1])
    assert len(find_matches(ref, friends, sets, include_craftable=False)) == 1
    assert find_matches(ref, [account("f", {2: CRAFT})], sets, include_craftable=False) == []


def test_partial_and_complete_only():
    ref = reference({1: OWNED})
    friends = [account("a", {2: OWNED}), account("b", {3: OWNED})]
    sets = [group("x", [1, 2])]
    results = find_matches(ref, friends, sets)
    assert len(results) == 1 and set(results[0]) == {"r", "a"}
    assert not is_complete(results[0], ["r", "a", "b"])
    assert find_matches(ref, friends, sets, complete_only=True) == []


def test_reference_required_and_no_transitive_join():
    sets = [group("x", [1, 2]), group("y", [2, 3])]
    assert find_matches(reference(), [account("a", {1: OWNED}), account("b", {2: OWNED})], sets) == []
    results = find_matches(reference({2: OWNED}), [account("a", {1: OWNED}), account("b", {3: OWNED})], sets)
    assert len(results) == 2
    assert all(len(r) == 2 and "r" in r for r in results)
    assert find_matches(reference({2: OWNED}), [account("a", {1: OWNED}), account("b", {3: OWNED})],
                        sets, complete_only=True) == []
    assert common_set_ids({"r": MatchSkin(1, 101, OWNED), "a": MatchSkin(2, 102, OWNED),
                           "b": MatchSkin(3, 103, OWNED)}, sets) == []


def test_overlapping_sets_deduplicate_and_report_all_namespaced_ids():
    sets = [group("same", [1, 2]), group("same", [1, 2], SetKind.OFFICIAL), group("z", [1, 2, 3])]
    results = find_matches(reference({1: OWNED}), [account("f", {2: OWNED})], sets)
    assert len(results) == 1
    assert common_set_ids(results[0], sets) == [
        SetKey(SetKind.CUSTOM, "same"), SetKey(SetKind.CUSTOM, "z"), SetKey(SetKind.OFFICIAL, "same")
    ]
    assert common_set_ids({}, sets) == []


def test_all_skin_choices_and_same_skin_or_champion_allowed():
    sets = [group("x", [1, 2], champions={1: 100, 2: 100})]
    results = find_matches(reference({1: OWNED, 2: OWNED}), [account("f", {1: OWNED, 2: OWNED})], sets)
    assert len(results) == 4
    assert {pairs(r) for r in results} == {
        (("f", f), ("r", r)) for f in (1, 2) for r in (1, 2)
    }
    assert len(find_matches(reference({1: OWNED}), [account("f", {1: OWNED})], [group("single", [1])])) == 1


def test_official_custom_empty_and_unknown_memberships():
    ref, friend = reference({1: OWNED}), account("f", {2: OWNED})
    custom = group("x", [1, 2])
    official = replace(custom, kind=SetKind.OFFICIAL)
    assert find_matches(ref, [friend], [custom]) == find_matches(ref, [friend], [official])
    assert find_matches(ref, [friend], [group("empty", [])]) == []
    assert find_matches(ref, [friend], [group("only", [1])]) == []
    assert find_matches(reference(), [account("f")], [custom]) == []


def test_metadata_resolution_and_conflicts():
    ref, friends = reference({1: OWNED}), [account("f", {2: OWNED})]
    bare = group("x", [1, 2], champions={})
    with pytest.raises(ValueError, match="Missing champion metadata"):
        find_matches(ref, friends, [bare])
    assert len(find_matches(ref, friends, [bare], skin_champions={1: 10, 2: 20})) == 1
    with pytest.raises(ValueError, match="Conflicting"):
        find_matches(ref, friends, [group("x", [1, 2])], skin_champions={1: 99})
    with pytest.raises(ValueError, match="Conflicting"):
        find_matches(ref, friends, [group("x", [1]), group("y", [1], champions={1: 99})])
    with pytest.raises(ValueError, match="outside"):
        find_matches(ref, friends, [group("x", [1], champions={2: 20})])
    with pytest.raises(ValueError, match="Duplicate set"):
        find_matches(ref, friends, [bare, bare])


def test_custom_set_normalization_retains_metadata():
    source = SkinSet("x", "Example", (SetMember(10, "A", "A", 1, "A skin"),))
    normalized = normalize_custom_sets([source])
    assert normalized[0].kind == SetKind.CUSTOM
    assert normalized[0].champion_ids == {1: 10}
    result = find_matches(reference({1: OWNED}), [account("f", {1: OWNED})], normalized)
    assert result[0]["r"].champion_id == 10


@pytest.mark.parametrize("ref,friends", [
    (None, [account("f")]),
    (AccountCollection(None, {}), [account("f")]),
    (account("r"), [account("f")]),
    (reference(), [account("f", kind=AccountType.PERSONAL)]),
    (reference(), [None]),
    (reference(), []),
    (reference(), [account(str(i)) for i in range(5)]),
    (reference(), [account("r")]),
    (reference(), [account("f"), account("f")]),
    (reference(), [account("")]),
    (reference({1: "INVALID"}), [account("f")]),
    (reference({True: OWNED}), [account("f")]),
    (reference(), [AccountCollection(Account("f", "F", AccountType.FRIEND), None)]),
])
def test_invalid_accounts_and_statuses(ref, friends):
    with pytest.raises(ValueError):
        find_matches(ref, friends, [])


def test_deterministic_order_and_unchanged_inputs():
    ref = reference({2: CRAFT, 1: OWNED})
    friends = [account("b", {4: CRAFT, 3: OWNED}), account("a", {3: OWNED, 2: CRAFT})]
    sets = [group("x", [1, 2, 3, 4]), group("y", [1, 3])]
    before = deepcopy((ref, friends, sets))
    expected = find_matches(ref, friends, sets)
    rng = Random(42)
    for _ in range(10):
        rng.shuffle(friends)
        rng.shuffle(sets)
        shuffled = [replace(f, skin_statuses=dict(reversed(list(f.skin_statuses.items())))) for f in friends]
        assert find_matches(replace(ref, skin_statuses=dict(reversed(list(ref.skin_statuses.items())))),
                            shuffled, sets) == expected
    assert ref == before[0]
    assert sorted(friends, key=lambda a: a.account.id) == sorted(before[1], key=lambda a: a.account.id)
    assert sorted(sets, key=lambda s: s.id) == sorted(before[2], key=lambda s: s.id)
    keys = [(not is_complete(r, ["r", "a", "b"]), -len(r),
             sum(s.status == CRAFT for s in r.values()), pairs(r)) for r in expected]
    assert keys == sorted(keys)
