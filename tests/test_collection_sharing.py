"""Round-trip and validation checks for collection sharing."""

import json

import pytest

from app.models.collection import AccountType, SkinStatus
from app.services.collection_sharing import SharingError, export_collections, read_collections
from app.storage.collection_store import CollectionStore


def test_round_trip_only_exports_selected_personal_accounts(tmp_path):
    file = tmp_path / "shared.json"
    with CollectionStore(tmp_path / "source.sqlite3") as source:
        main = source.create_account("Main")
        alt = source.create_account("Alt")
        friend = source.create_account("Unrelated Friend", AccountType.FRIEND)
        source.set_champion_owned(main.id, 103, True)
        source.set_skin_status(main.id, 103000, SkinStatus.OWNED)
        source.set_skin_status(main.id, 103001, SkinStatus.CRAFTABLE)
        export_collections(source, [main.id], file)
        with pytest.raises(SharingError):
            export_collections(source, [friend.id], tmp_path / "bad.json")
    records = read_collections(file)
    assert [record.source_id for record in records] == [main.id]
    assert alt.id not in file.read_text()

    with CollectionStore(tmp_path / "destination.sqlite3") as destination:
        personal = destination.create_account("Local")
        imported = destination.import_accounts(records, "Alex", set())[0]
        assert imported.type == AccountType.FRIEND
        assert destination.friend_collections() == [("Alex", imported)]
        assert destination.champion_owned(imported.id, 103)
        assert destination.skin_status(imported.id, 103001) == SkinStatus.CRAFTABLE
        assert not destination.champion_owned(personal.id, 103)
        assert destination.import_accounts(records, "Alex", set()) == []
        with CollectionStore(tmp_path / "source.sqlite3") as source:
            source.set_champion_owned(main.id, 103, False)
            source.set_skin_status(main.id, 103000, SkinStatus.NOT_OWNED)
            export_collections(source, [main.id], file)
        updated = destination.import_accounts(read_collections(file), "Alex", {main.id})[0]
        assert updated.id == imported.id
        assert not destination.champion_owned(updated.id, 103)
        assert destination.skin_status(updated.id, 103000) == SkinStatus.NOT_OWNED
        destination.remove_imported_account(updated.id)
        assert destination.friend_collections() == []
        assert destination.get_account(personal.id) == personal
        with pytest.raises(ValueError):
            destination.remove_imported_account(personal.id)


def test_multiple_accounts_share_friend_group(tmp_path):
    with CollectionStore(tmp_path / "source.sqlite3") as source:
        first = source.create_account("Main")
        second = source.create_account("Alt")
        export_collections(source, [first.id, second.id], tmp_path / "shared.json")
    with CollectionStore(tmp_path / "destination.sqlite3") as destination:
        destination.import_accounts(read_collections(tmp_path / "shared.json"), "Sam", set())
        assert [name for name, _ in destination.friend_collections()] == ["Sam", "Sam"]


@pytest.mark.parametrize("payload", [
    "{bad json",
    json.dumps({"format_version": 99, "accounts": []}),
    json.dumps({"format_version": 1, "accounts": []}),
    json.dumps({"format_version": 1, "accounts": [{"id": "a", "display_name": "A"}]}),
    json.dumps({
        "format_version": 1,
        "accounts": [{"id": "a", "display_name": "A", "champion_ownership": [],
                      "skin_statuses": [{"skin_id": 1, "status": "INVALID"}]}],
    }),
    json.dumps({"format_version": 1, "accounts": [], "custom_skin_sets": [{"name": "Set"}]}),
])
def test_invalid_files_are_rejected(tmp_path, payload):
    file = tmp_path / "invalid.json"
    file.write_text(payload)
    with pytest.raises(SharingError):
        read_collections(file)
