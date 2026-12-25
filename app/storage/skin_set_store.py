"""Persistence for custom skin sets."""

import sqlite3
import json
from dataclasses import asdict
from uuid import NAMESPACE_URL, uuid4, uuid5

from app.models.skin_sets import OfficialSetDefinition, SetMember, SetSource, SkinSet

SCHEMA = """
CREATE TABLE IF NOT EXISTS skin_sets (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (length(trim(name)) > 0),
    source TEXT NOT NULL DEFAULT 'CUSTOM',
    source_id INTEGER
);
CREATE TABLE IF NOT EXISTS skin_set_members (
    set_id TEXT NOT NULL REFERENCES skin_sets(id) ON DELETE CASCADE,
    champion_id INTEGER NOT NULL,
    champion_key TEXT NOT NULL,
    champion_name TEXT NOT NULL,
    skin_id INTEGER NOT NULL,
    skin_name TEXT NOT NULL,
    PRIMARY KEY (set_id, skin_id)
);
CREATE TABLE IF NOT EXISTS official_set_sync (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    version TEXT NOT NULL
);
"""


class SkinSetStore:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection
        self.connection.executescript(SCHEMA)
        columns = {row["name"] for row in self.connection.execute("PRAGMA table_info(skin_sets)")}
        with self.connection:
            if "source" not in columns:
                self.connection.execute("ALTER TABLE skin_sets ADD COLUMN source TEXT NOT NULL DEFAULT 'CUSTOM'")
            if "source_id" not in columns:
                self.connection.execute("ALTER TABLE skin_sets ADD COLUMN source_id INTEGER")
            self.connection.execute(
                """CREATE UNIQUE INDEX IF NOT EXISTS skin_sets_source_id
                   ON skin_sets(source, source_id) WHERE source_id IS NOT NULL"""
            )

    def list_sets(self) -> list[SkinSet]:
        rows = self.connection.execute(
            "SELECT id, name, source, source_id FROM skin_sets ORDER BY name"
        ).fetchall()
        members = {}
        for row in self.connection.execute(
            """SELECT set_id, champion_id, champion_key, champion_name, skin_id, skin_name
               FROM skin_set_members ORDER BY champion_name, skin_name"""
        ):
            members.setdefault(row["set_id"], []).append(SetMember(*tuple(row)[1:]))
        return [SkinSet(row["id"], row["name"], tuple(members.get(row["id"], ())),
                        SetSource(row["source"]), row["source_id"]) for row in rows]

    def get_set(self, set_id: str) -> SkinSet | None:
        row = self.connection.execute(
            "SELECT id, name, source, source_id FROM skin_sets WHERE id = ?", (set_id,)
        ).fetchone()
        if row is None:
            return None
        members = self.connection.execute(
            """SELECT champion_id, champion_key, champion_name, skin_id, skin_name
               FROM skin_set_members WHERE set_id = ? ORDER BY champion_name, skin_name""",
            (set_id,),
        ).fetchall()
        return SkinSet(row["id"], row["name"], tuple(SetMember(*member) for member in members),
                       SetSource(row["source"]), row["source_id"])

    def _require_custom(self, set_id: str) -> None:
        row = self.connection.execute("SELECT source FROM skin_sets WHERE id = ?", (set_id,)).fetchone()
        if row is None or row["source"] != SetSource.CUSTOM.value:
            raise ValueError("Only custom skin sets can be edited.")

    def _name_owner(self, name: str) -> str | None:
        normalized = name.strip().casefold()
        return next((row["id"] for row in self.connection.execute("SELECT id, name FROM skin_sets")
                     if row["name"].strip().casefold() == normalized), None)

    def official_sync_version(self) -> str | None:
        row = self.connection.execute("SELECT version FROM official_set_sync WHERE singleton = 1").fetchone()
        return row["version"] if row else None

    @staticmethod
    def _name(name: str) -> str:
        name = name.strip()
        if not name:
            raise ValueError("A skin set name is required.")
        return name

    def create_set(self, name: str) -> SkinSet:
        name = self._name(name)
        if self._name_owner(name):
            raise ValueError("A skin set with that name already exists.")
        set_id = str(uuid4())
        try:
            with self.connection:
                self.connection.execute("INSERT INTO skin_sets (id, name) VALUES (?, ?)", (set_id, name))
        except sqlite3.IntegrityError as error:
            raise ValueError("A skin set with that name already exists.") from error
        return SkinSet(set_id, name)

    def rename_set(self, set_id: str, name: str) -> None:
        self._require_custom(set_id)
        name = self._name(name)
        owner = self._name_owner(name)
        if owner and owner != set_id:
            raise ValueError("A skin set with that name already exists.")
        try:
            with self.connection:
                cursor = self.connection.execute("UPDATE skin_sets SET name = ? WHERE id = ?", (name, set_id))
                if not cursor.rowcount:
                    raise ValueError("Skin set not found.")
        except sqlite3.IntegrityError as error:
            raise ValueError("A skin set with that name already exists.") from error

    def add_member(self, set_id: str, member: SetMember) -> None:
        self._require_custom(set_id)
        try:
            with self.connection:
                self.connection.execute(
                    """INSERT INTO skin_set_members
                       (set_id, champion_id, champion_key, champion_name, skin_id, skin_name)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (set_id, member.champion_id, member.champion_key, member.champion_name,
                     member.skin_id, member.skin_name),
                )
        except sqlite3.IntegrityError as error:
            raise ValueError("The skin is already in this set or the set no longer exists.") from error

    def remove_member(self, set_id: str, skin_id: int) -> None:
        self._require_custom(set_id)
        with self.connection:
            self.connection.execute(
                "DELETE FROM skin_set_members WHERE set_id = ? AND skin_id = ?", (set_id, skin_id)
            )

    def merge_sets(self, target_id: str, source_ids: list[str]) -> int:
        """Copy members from existing sets into the target, skipping duplicate skins."""
        sources = list(dict.fromkeys(source_ids))
        self._require_custom(target_id)
        if target_id in sources:
            raise ValueError("A set cannot import itself.")
        with self.connection:
            for set_id in [target_id, *sources]:
                if self.get_set(set_id) is None:
                    raise ValueError("A selected skin set no longer exists.")
            added = 0
            for source_id in sources:
                cursor = self.connection.execute(
                    """INSERT INTO skin_set_members
                       (set_id, champion_id, champion_key, champion_name, skin_id, skin_name)
                       SELECT ?, champion_id, champion_key, champion_name, skin_id, skin_name
                       FROM skin_set_members WHERE set_id = ?
                       ON CONFLICT(set_id, skin_id) DO NOTHING""",
                    (target_id, source_id),
                )
                added += cursor.rowcount
        return added

    def delete_set(self, set_id: str) -> None:
        self._require_custom(set_id)
        with self.connection:
            self.connection.execute("DELETE FROM skin_sets WHERE id = ?", (set_id,))

    def sync_official_sets(self, version: str, definitions: list[OfficialSetDefinition]) -> tuple[int, int]:
        """Apply a complete scan atomically. Preserve custom sets and absent source lines."""
        if not version or not definitions:
            raise ValueError("A nonempty official set snapshot is required.")
        seen = set()
        for definition in definitions:
            if (type(definition.source_id) is not int or definition.source_id <= 0
                    or definition.source_id in seen or not definition.name.strip()
                    or not definition.members):
                raise ValueError("Invalid official set definition.")
            seen.add(definition.source_id)
        updated = skipped = 0
        with self.connection:
            for definition in sorted(definitions, key=lambda d: d.source_id):
                name = definition.name.strip()
                row = self.connection.execute(
                    "SELECT id FROM skin_sets WHERE source = ? AND source_id = ?",
                    (SetSource.COMMUNITY_DRAGON.value, definition.source_id),
                ).fetchone()
                owner = self._name_owner(name)
                if owner and (row is None or owner != row["id"]):
                    skipped += 1
                    continue
                set_id = row["id"] if row else str(uuid5(
                    NAMESPACE_URL, f"lol-community-dragon-skin-line:{definition.source_id}"
                ))
                if row:
                    self.connection.execute("UPDATE skin_sets SET name = ? WHERE id = ?", (name, set_id))
                    self.connection.execute("DELETE FROM skin_set_members WHERE set_id = ?", (set_id,))
                else:
                    self.connection.execute(
                        "INSERT INTO skin_sets (id, name, source, source_id) VALUES (?, ?, ?, ?)",
                        (set_id, name, SetSource.COMMUNITY_DRAGON.value, definition.source_id),
                    )
                self.connection.executemany(
                    """INSERT INTO skin_set_members
                       (set_id, champion_id, champion_key, champion_name, skin_id, skin_name)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    [(set_id, m.champion_id, m.champion_key, m.champion_name, m.skin_id, m.skin_name)
                     for m in definition.members],
                )
                updated += 1
            self.connection.execute(
                """INSERT INTO official_set_sync (singleton, version) VALUES (1, ?)
                   ON CONFLICT(singleton) DO UPDATE SET version = excluded.version""", (version,)
            )
        return updated, skipped

    def sets_for_skin(self, skin_id: int) -> list[tuple[str, str]]:
        return [(id, name) for id, name, _ in self.set_sources_for_skin(skin_id)]

    def set_sources_for_skin(self, skin_id: int) -> list[tuple[str, str, SetSource]]:
        rows = self.connection.execute(
            """SELECT skin_sets.id, skin_sets.name, skin_sets.source FROM skin_sets
               JOIN skin_set_members ON skin_sets.id = skin_set_members.set_id
               WHERE skin_set_members.skin_id = ? ORDER BY skin_sets.name""", (skin_id,)
        ).fetchall()
        return [(row["id"], row["name"], SetSource(row["source"])) for row in rows]

    def import_sets_in_transaction(self, sets: list[SkinSet]) -> None:
        """Add shared definitions without overwriting local sets."""
        for skin_set in sets:
            if skin_set.source != SetSource.CUSTOM:
                continue
            existing = self.get_set(skin_set.id)
            members = sorted(skin_set.members, key=lambda member: member.skin_id)
            same_name = existing and (
                existing.name == skin_set.name or existing.name.startswith(skin_set.name + " (imported ")
            )
            if same_name and sorted(
                existing.members, key=lambda member: member.skin_id
            ) == members:
                continue
            set_id = skin_set.id
            if existing:
                content = json.dumps(asdict(skin_set), sort_keys=True)
                set_id = str(uuid5(NAMESPACE_URL, "lol-collection-set:" + content))
                if self.get_set(set_id):
                    continue
            name = skin_set.name
            suffix = 1
            while self.connection.execute(
                "SELECT 1 FROM skin_sets WHERE name = ? COLLATE NOCASE", (name,)
            ).fetchone():
                suffix += 1
                name = f"{skin_set.name} (imported {suffix})"
            self.connection.execute("INSERT INTO skin_sets (id, name) VALUES (?, ?)", (set_id, name))
            self.connection.executemany(
                """INSERT INTO skin_set_members
                   (set_id, champion_id, champion_key, champion_name, skin_id, skin_name)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                [(set_id, m.champion_id, m.champion_key, m.champion_name, m.skin_id, m.skin_name)
                 for m in members],
            )
