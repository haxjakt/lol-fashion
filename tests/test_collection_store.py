"""Verify persistence and account independence using temporary databases."""

import sqlite3

import pytest

from app.models.collection import AccountType, SkinStatus
from app.storage.collection_store import CollectionStore


def test_accounts_and_collection_survive_reopening(tmp_path):
    path = tmp_path / "collections.sqlite3"
    with CollectionStore(path) as store:
        main = store.create_account(" Main ")
        alt = store.create_account("Alt")
        assert main.display_name == "Main"
        assert main.type == AccountType.PERSONAL
        store.set_champion_owned(main.id, 103, True)
        store.set_skin_status(main.id, 103000, SkinStatus.OWNED)
        store.set_skin_status(alt.id, 103000, SkinStatus.CRAFTABLE)

    with CollectionStore(path) as store:
        assert store.get_account(main.id) == main
        assert set(store.list_accounts()) == {main, alt}
        assert store.champion_owned(main.id, 103)
        assert not store.champion_owned(alt.id, 103)
        assert store.skin_status(main.id, 103000) == SkinStatus.OWNED
        assert store.skin_status(alt.id, 103000) == SkinStatus.CRAFTABLE
        assert store.skin_status(alt.id, 103001) == SkinStatus.NOT_OWNED


def test_updates_are_independent(tmp_path):
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        first = store.create_account("First")
        second = store.create_account("Second")
        store.set_champion_owned(first.id, 103, True)
        store.set_champion_owned(second.id, 103, True)
        store.set_champion_owned(first.id, 103, False)
        store.set_skin_status(first.id, 103000, SkinStatus.OWNED)
        store.set_skin_status(first.id, 103000, SkinStatus.NOT_OWNED)
        store.set_skin_status(second.id, 103000, SkinStatus.CRAFTABLE)
        assert not store.champion_owned(first.id, 103)
        assert store.champion_owned(second.id, 103)
        assert store.skin_status(first.id, 103000) == SkinStatus.NOT_OWNED
        assert store.skin_status(second.id, 103000) == SkinStatus.CRAFTABLE


def test_account_validation_and_unknown_account_writes(tmp_path):
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        with pytest.raises(ValueError):
            store.create_account("   ")
        with pytest.raises(sqlite3.IntegrityError):
            store.set_champion_owned("missing", 103, True)
        with pytest.raises(sqlite3.IntegrityError):
            store.set_skin_status("missing", 103000, SkinStatus.OWNED)
        assert store.list_accounts() == []


def test_skin_status_does_not_change_champion_ownership(tmp_path):
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        account = store.create_account("Main")
        store.set_skin_status(account.id, 103000, SkinStatus.OWNED)
        assert not store.champion_owned(account.id, 103)


def test_rename_only_personal_accounts(tmp_path):
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        personal = store.create_account("Main")
        friend = store.create_account("Friend", AccountType.FRIEND)
        renamed = store.rename_personal_account(personal.id, " New Name ")
        assert renamed.id == personal.id
        assert renamed.display_name == "New Name"
        with pytest.raises(ValueError):
            store.rename_personal_account(personal.id, "  ")
        with pytest.raises(ValueError):
            store.rename_personal_account(friend.id, "Changed")
        assert store.get_account(friend.id) == friend


def test_selected_account_persists_by_id_and_excludes_friends(tmp_path):
    path = tmp_path / "collections.sqlite3"
    with CollectionStore(path) as store:
        account = store.create_account("Main")
        friend = store.create_account("Friend", AccountType.FRIEND)
        assert store.last_selected_account_id() is None
        store.set_selected_account(account.id)
        store.rename_personal_account(account.id, "Renamed")
        with pytest.raises(ValueError):
            store.set_selected_account(friend.id)
        with pytest.raises(ValueError):
            store.set_selected_account("missing")

    with CollectionStore(path) as store:
        assert store.last_selected_account_id() == account.id
