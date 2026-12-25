"""CommunityDragon grouping, synchronization and preservation checks."""

import os
import sqlite3

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import httpx
import pytest
from PySide6.QtWidgets import QApplication

from app.gui.skin_set_admin import SkinSetAdmin
from app.models.catalog import Champion
from app.models.collection import SkinStatus
from app.models.matching import SetKind
from app.models.sharing import SharedAccount
from app.models.skin_sets import OfficialSetDefinition, SetMember, SetSource
from app.services import official_skin_sets
from app.services.community_dragon import CommunityDragon
from app.services.match_session import load_match_session, match_rows
from app.services.official_skin_sets import OfficialSetError, group_skin_lines, line_names
from app.storage.collection_store import CollectionStore

ASHE = Champion(22, "Ashe", "Ashe", "Ashe.png")
LULU = Champion(117, "Lulu", "Lulu", "Lulu.png")
A = SetMember(22, "Ashe", "Ashe", 22011, "Cosmic Queen Ashe")
L = SetMember(117, "Lulu", "Lulu", 117014, "Cosmic Enchantress Lulu")


def champion_data(champion, skin_id, name, lines):
    return {"id": champion.id, "skins": [
        {"id": skin_id, "name": name, "skinLines": [{"id": id} for id in lines],
         "chromas": [{"id": 999, "skinLines": [{"id": 91}]}]}
    ]}


def test_group_by_all_known_line_ids_without_chromas():
    names = line_names([{"id": 43, "name": " Cosmic "}, {"id": 91, "name": "K/DA"},
                        {"id": 0, "name": ""}, None])
    definitions = group_skin_lines(names, [
        (ASHE, champion_data(ASHE, A.skin_id, A.skin_name, [43, 91, 9999])),
        (LULU, champion_data(LULU, L.skin_id, L.skin_name, [43])),
    ])
    assert [(d.source_id, d.name) for d in definitions] == [(43, "Cosmic"), (91, "K/DA")]
    assert set(definitions[0].members) == {A, L}
    assert definitions[1].members == (A,)
    with pytest.raises(OfficialSetError):
        group_skin_lines(names, [(ASHE, {"id": 22, "skins": [{"id": 22011, "name": "A"}]})])
    with pytest.raises(OfficialSetError):
        group_skin_lines(names, [(ASHE, {"id": 117, "skins": []})])


def test_sync_preserves_custom_collisions_and_updates_by_source_id(tmp_path):
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        sets = store.skin_sets
        custom = sets.create_set("  cOsMiC  ")
        sets.add_member(custom.id, A)
        defs = [OfficialSetDefinition(43, " COSMIC ", (A, L)),
                OfficialSetDefinition(91, "K/DA", (A,))]
        assert sets.sync_official_sets("16.1.1", defs) == (1, 1)
        assert sets.get_set(custom.id).members == (A,)
        official = next(s for s in sets.list_sets() if s.source == SetSource.COMMUNITY_DRAGON)
        assert official.source_id == 91
        assert sets.sync_official_sets("16.1.1", defs) == (1, 1)
        assert len(sets.list_sets()) == 2
        assert sets.sync_official_sets("16.2.1", [OfficialSetDefinition(91, "K/DA updated", (A, L))]) == (1, 0)
        updated = sets.get_set(official.id)
        assert updated.name == "K/DA updated" and set(updated.members) == {A, L}
        collision = sets.create_set("New Name")
        assert sets.sync_official_sets("16.3.1", [OfficialSetDefinition(91, " new name ", (L,))]) == (0, 1)
        assert sets.get_set(official.id) == updated
        assert sets.get_set(collision.id).members == ()
        assert sets.get_set(custom.id).members == (A,)
        with pytest.raises(ValueError):
            sets.add_member(official.id, L)
        with pytest.raises(ValueError):
            sets.remove_member(official.id, A.skin_id)
        with pytest.raises(ValueError):
            sets.rename_set(official.id, "Other")
        with pytest.raises(ValueError):
            sets.delete_set(official.id)
        with pytest.raises(ValueError):
            sets.merge_sets(official.id, [custom.id])
        assert sets.merge_sets(collision.id, [official.id]) == 2


def test_legacy_database_migration_preserves_members_and_statuses(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.executescript("""
            CREATE TABLE skin_sets (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE);
            CREATE TABLE skin_set_members (
                set_id TEXT, champion_id INTEGER, champion_key TEXT, champion_name TEXT,
                skin_id INTEGER, skin_name TEXT, PRIMARY KEY(set_id, skin_id));
            INSERT INTO skin_sets VALUES ('legacy', 'Cosmic');
            INSERT INTO skin_set_members VALUES ('legacy',22,'Ashe','Ashe',22011,'Cosmic Queen Ashe');
        """)
    with CollectionStore(path) as store:
        account = store.create_account("Main")
        store.set_skin_status(account.id, A.skin_id, SkinStatus.OWNED)
        old = store.skin_sets.get_set("legacy")
        assert old.source == SetSource.CUSTOM and old.members == (A,)
        store.skin_sets.sync_official_sets("16.1.1", [OfficialSetDefinition(43, "Cosmic", (A, L))])
        assert store.skin_status(account.id, A.skin_id) == SkinStatus.OWNED
        assert store.skin_sets.get_set("legacy") == old


def test_official_sets_match_and_are_read_only_in_editor(tmp_path):
    app = QApplication.instance() or QApplication([])
    with CollectionStore(tmp_path / "collections.sqlite3") as store:
        personal = store.create_account("Main")
        store.set_skin_status(personal.id, A.skin_id, SkinStatus.OWNED)
        friend = store.import_accounts([SharedAccount("f", "Friend", {}, {L.skin_id: SkinStatus.CRAFTABLE})],
                                       None, set())[0]
        store.skin_sets.sync_official_sets("16.1.1", [OfficialSetDefinition(43, "Cosmic", (A, L))])
        session = load_match_session(store, personal.id, [friend.id])
        assert session.sets[0].kind == SetKind.OFFICIAL
        assert len(match_rows(session)) == 1
        admin = SkinSetAdmin(store.skin_sets)
        admin.show_sets()
        assert admin.sets_table.item(0, 2).text() == "CommunityDragon"
        admin.open_set(store.skin_sets.list_sets()[0].id)
        assert not admin.add_button.isEnabled() and not admin.delete_button.isEnabled()
        assert not admin.import_button.isEnabled()
        admin.close()


def test_fetch_failure_never_produces_a_partial_snapshot(monkeypatch):
    class FakeDragon:
        def skin_lines(self, version, refresh=False):
            return [{"id": 43, "name": "Cosmic"}]

        def champion_data(self, version, champion_id, refresh=False):
            return champion_data(ASHE, A.skin_id, A.skin_name, [43]) if champion_id == 22 else {}

        def close(self):
            pass

    monkeypatch.setattr(official_skin_sets, "CommunityDragon", FakeDragon)
    with pytest.raises(OfficialSetError, match="unavailable"):
        official_skin_sets.fetch_official_sets("16.1.1", [ASHE, LULU])


def test_failed_refresh_keeps_cached_metadata(tmp_path):
    def respond(request):
        return httpx.Response(200, json=[{"id": 43, "name": "Cosmic"}])

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        dragon = CommunityDragon(tmp_path, client)
        assert dragon.skin_lines("16.1.1")[0]["name"] == "Cosmic"

    def offline(request):
        raise httpx.ConnectError("offline", request=request)

    with httpx.Client(transport=httpx.MockTransport(offline)) as client:
        dragon = CommunityDragon(tmp_path, client)
        assert dragon.skin_lines("16.1.1", refresh=True) == []
        assert dragon.skin_lines("16.1.1")[0]["name"] == "Cosmic"
