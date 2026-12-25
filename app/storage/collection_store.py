"""SQLite persistence for account collections."""

import sqlite3
from pathlib import Path
from uuid import uuid4

from app.models.collection import Account, AccountType, SkinStatus
from app.models.sharing import SharedAccount
from app.models.skin_sets import SkinSet
from app.storage.skin_set_store import SkinSetStore

DEFAULT_DATABASE = Path(__file__).resolve().parents[2] / "data" / "collections.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
    type TEXT NOT NULL CHECK (type IN ('PERSONAL', 'FRIEND'))
);
CREATE TABLE IF NOT EXISTS selected_account (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS imported_accounts (
    account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    source_id TEXT NOT NULL UNIQUE,
    friend_name TEXT NOT NULL CHECK (length(trim(friend_name)) > 0)
);
CREATE TABLE IF NOT EXISTS champion_ownership (
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    champion_id INTEGER NOT NULL,
    owned INTEGER NOT NULL CHECK (owned IN (0, 1)),
    PRIMARY KEY (account_id, champion_id)
);
CREATE TABLE IF NOT EXISTS skin_statuses (
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    skin_id INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('NOT_OWNED', 'OWNED', 'CRAFTABLE')),
    PRIMARY KEY (account_id, skin_id)
);
"""


class CollectionStore:
    """Open and initialize a local collection database.

    Catalog IDs come from Data Dragon. The downloaded catalog is stored
    separately, so a catalog refresh cannot remove collection records.
    """

    def __init__(self, path: Path = DEFAULT_DATABASE):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        try:
            self.connection.execute("PRAGMA foreign_keys = ON")
            self.connection.executescript(SCHEMA)
            self.skin_sets = SkinSetStore(self.connection)
        except sqlite3.Error:
            self.connection.close()
            raise

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> "CollectionStore":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    @staticmethod
    def _account(row: sqlite3.Row) -> Account:
        return Account(row["id"], row["display_name"], AccountType(row["type"]))

    def create_account(
        self, display_name: str, account_type: AccountType = AccountType.PERSONAL
    ) -> Account:
        name = display_name.strip()
        if not name:
            raise ValueError("An account display name is required.")
        account = Account(str(uuid4()), name, AccountType(account_type))
        with self.connection:
            self.connection.execute(
                "INSERT INTO accounts (id, display_name, type) VALUES (?, ?, ?)",
                (account.id, account.display_name, account.type.value),
            )
        return account

    def get_account(self, account_id: str) -> Account | None:
        row = self.connection.execute(
            "SELECT id, display_name, type FROM accounts WHERE id = ?", (account_id,)
        ).fetchone()
        return self._account(row) if row else None

    def list_accounts(self) -> list[Account]:
        rows = self.connection.execute(
            "SELECT id, display_name, type FROM accounts ORDER BY display_name, id"
        ).fetchall()
        return [self._account(row) for row in rows]

    def collection_records(self, account_id: str) -> tuple[dict[int, bool], dict[int, SkinStatus]]:
        champions = self.connection.execute(
            "SELECT champion_id, owned FROM champion_ownership WHERE account_id = ?", (account_id,)
        ).fetchall()
        skins = self.connection.execute(
            "SELECT skin_id, status FROM skin_statuses WHERE account_id = ?", (account_id,)
        ).fetchall()
        return (
            {row["champion_id"]: bool(row["owned"]) for row in champions},
            {row["skin_id"]: SkinStatus(row["status"]) for row in skins},
        )

    def friend_collections(self) -> list[tuple[str, Account]]:
        rows = self.connection.execute(
            """SELECT imported_accounts.friend_name, accounts.id, accounts.display_name, accounts.type
               FROM imported_accounts JOIN accounts ON accounts.id = imported_accounts.account_id
               ORDER BY imported_accounts.friend_name, accounts.display_name, accounts.id"""
        ).fetchall()
        return [(row["friend_name"], self._account(row)) for row in rows]

    def imported_source_ids(self) -> set[str]:
        return {row[0] for row in self.connection.execute("SELECT source_id FROM imported_accounts")}

    def import_personal_accounts(
        self, accounts: list[SharedAccount], update_ids: set[str], skin_sets: list[SkinSet] | None = None,
    ) -> list[Account]:
        """Restore personal accounts using their exported IDs for future transfers."""
        imported = []
        relevant_skins = set()
        with self.connection:
            for record in accounts:
                if not record.source_id or not record.display_name.strip():
                    raise ValueError("An account ID and display name are required.")
                existing = self.get_account(record.source_id)
                if existing and existing.type != AccountType.PERSONAL:
                    raise ValueError("An account with this ID already exists as a friend.")
                if existing:
                    if record.source_id not in update_ids:
                        continue
                    self.connection.execute("UPDATE accounts SET display_name = ? WHERE id = ?",
                                            (record.display_name, record.source_id))
                    self.connection.execute("DELETE FROM champion_ownership WHERE account_id = ?", (record.source_id,))
                    self.connection.execute("DELETE FROM skin_statuses WHERE account_id = ?", (record.source_id,))
                else:
                    self.connection.execute(
                        "INSERT INTO accounts (id, display_name, type) VALUES (?, ?, 'PERSONAL')",
                        (record.source_id, record.display_name),
                    )
                self.connection.executemany(
                    "INSERT INTO champion_ownership (account_id, champion_id, owned) VALUES (?, ?, ?)",
                    [(record.source_id, key, int(value)) for key, value in record.champions.items()],
                )
                self.connection.executemany(
                    "INSERT INTO skin_statuses (account_id, skin_id, status) VALUES (?, ?, ?)",
                    [(record.source_id, key, value.value) for key, value in record.skins.items()],
                )
                imported.append(Account(record.source_id, record.display_name, AccountType.PERSONAL))
                relevant_skins.update(key for key, status in record.skins.items() if status != SkinStatus.NOT_OWNED)
            if skin_sets:
                self.skin_sets.import_sets_in_transaction([
                    skin_set for skin_set in skin_sets
                    if any(member.skin_id in relevant_skins for member in skin_set.members)
                ])
        return imported

    def import_accounts(
        self, accounts: list[SharedAccount], friend_name: str | None, update_ids: set[str],
        skin_sets: list[SkinSet] | None = None,
    ) -> list[Account]:
        if friend_name is not None and not friend_name.strip():
            raise ValueError("A friend name is required.")
        imported = []
        imported_skin_ids = set()
        with self.connection:
            for record in accounts:
                row = self.connection.execute(
                    "SELECT account_id FROM imported_accounts WHERE source_id = ?", (record.source_id,)
                ).fetchone()
                if row:
                    if record.source_id not in update_ids:
                        continue
                    account_id = row["account_id"]
                    self.connection.execute(
                        "UPDATE accounts SET display_name = ? WHERE id = ? AND type = 'FRIEND'",
                        (record.display_name, account_id),
                    )
                    self.connection.execute("DELETE FROM champion_ownership WHERE account_id = ?", (account_id,))
                    self.connection.execute("DELETE FROM skin_statuses WHERE account_id = ?", (account_id,))
                else:
                    account_id = str(uuid4())
                    self.connection.execute(
                        "INSERT INTO accounts (id, display_name, type) VALUES (?, ?, 'FRIEND')",
                        (account_id, record.display_name),
                    )
                    self.connection.execute(
                        "INSERT INTO imported_accounts (account_id, source_id, friend_name) VALUES (?, ?, ?)",
                        (account_id, record.source_id, friend_name.strip() if friend_name else record.display_name),
                    )
                self.connection.executemany(
                    "INSERT INTO champion_ownership (account_id, champion_id, owned) VALUES (?, ?, ?)",
                    [(account_id, key, int(value)) for key, value in record.champions.items()],
                )
                self.connection.executemany(
                    "INSERT INTO skin_statuses (account_id, skin_id, status) VALUES (?, ?, ?)",
                    [(account_id, key, value.value) for key, value in record.skins.items()],
                )
                imported.append(Account(account_id, record.display_name, AccountType.FRIEND))
                imported_skin_ids.update(
                    key for key, status in record.skins.items() if status != SkinStatus.NOT_OWNED
                )
            if skin_sets:
                self.skin_sets.import_sets_in_transaction([
                    skin_set for skin_set in skin_sets
                    if any(member.skin_id in imported_skin_ids for member in skin_set.members)
                ])
        return imported

    def remove_imported_account(self, account_id: str) -> None:
        with self.connection:
            cursor = self.connection.execute(
                """DELETE FROM accounts WHERE id = ? AND type = 'FRIEND'
                   AND id IN (SELECT account_id FROM imported_accounts)""",
                (account_id,),
            )
            if not cursor.rowcount:
                raise ValueError("Imported account not found.")

    def remove_personal_account(self, account_id: str) -> None:
        """Delete a personal account and its collection through foreign-key cascades."""
        with self.connection:
            cursor = self.connection.execute(
                "DELETE FROM accounts WHERE id = ? AND type = 'PERSONAL'", (account_id,)
            )
            if not cursor.rowcount:
                raise ValueError("Personal account not found.")

    def last_selected_account_id(self) -> str | None:
        row = self.connection.execute(
            """SELECT accounts.id FROM selected_account
               JOIN accounts ON accounts.id = selected_account.account_id
               WHERE selected_account.singleton = 1 AND accounts.type = ?""",
            (AccountType.PERSONAL.value,),
        ).fetchone()
        return row["id"] if row else None

    def set_selected_account(self, account_id: str) -> None:
        account = self.get_account(account_id)
        if account is None or account.type != AccountType.PERSONAL:
            raise ValueError("Personal account not found.")
        if self.last_selected_account_id() == account_id:
            return
        with self.connection:
            self.connection.execute(
                """INSERT INTO selected_account (singleton, account_id) VALUES (1, ?)
                   ON CONFLICT(singleton) DO UPDATE SET account_id = excluded.account_id""",
                (account_id,),
            )

    def rename_personal_account(self, account_id: str, display_name: str) -> Account:
        name = display_name.strip()
        if not name:
            raise ValueError("An account display name is required.")
        with self.connection:
            cursor = self.connection.execute(
                "UPDATE accounts SET display_name = ? WHERE id = ? AND type = ?",
                (name, account_id, AccountType.PERSONAL.value),
            )
            if not cursor.rowcount:
                raise ValueError("Personal account not found.")
        account = self.get_account(account_id)
        assert account is not None
        return account

    def set_champion_owned(self, account_id: str, champion_id: int, owned: bool) -> None:
        with self.connection:
            self.connection.execute(
                """INSERT INTO champion_ownership (account_id, champion_id, owned)
                   VALUES (?, ?, ?)
                   ON CONFLICT(account_id, champion_id)
                   DO UPDATE SET owned = excluded.owned""",
                (account_id, champion_id, int(owned)),
            )

    def champion_owned(self, account_id: str, champion_id: int) -> bool:
        row = self.connection.execute(
            "SELECT owned FROM champion_ownership WHERE account_id = ? AND champion_id = ?",
            (account_id, champion_id),
        ).fetchone()
        return bool(row["owned"]) if row else False

    def owned_champion_ids(self, account_id: str) -> set[int]:
        rows = self.connection.execute(
            "SELECT champion_id FROM champion_ownership WHERE account_id = ? AND owned = 1",
            (account_id,),
        ).fetchall()
        return {row["champion_id"] for row in rows}

    def set_champion_with_classic(
        self, account_id: str, champion_id: int, classic_skin_id: int, owned: bool
    ) -> None:
        """Update champion and classic ownership together."""
        with self.connection:
            self.connection.execute(
                """INSERT INTO champion_ownership (account_id, champion_id, owned)
                   VALUES (?, ?, ?)
                   ON CONFLICT(account_id, champion_id)
                   DO UPDATE SET owned = excluded.owned""",
                (account_id, champion_id, int(owned)),
            )
            if owned:
                self.connection.execute(
                    """INSERT INTO skin_statuses (account_id, skin_id, status)
                       VALUES (?, ?, 'OWNED')
                       ON CONFLICT(account_id, skin_id)
                       DO UPDATE SET status = excluded.status""",
                    (account_id, classic_skin_id),
                )
            else:
                self.connection.execute(
                    """UPDATE skin_statuses SET status = 'NOT_OWNED'
                       WHERE account_id = ? AND skin_id = ? AND status = 'OWNED'""",
                    (account_id, classic_skin_id),
                )

    def owned_skin_ids(self, account_id: str) -> set[int]:
        rows = self.connection.execute(
            "SELECT skin_id FROM skin_statuses WHERE account_id = ? AND status = 'OWNED'",
            (account_id,),
        ).fetchall()
        return {row["skin_id"] for row in rows}

    def set_skin_status(self, account_id: str, skin_id: int, status: SkinStatus) -> None:
        status = SkinStatus(status)
        with self.connection:
            self.connection.execute(
                """INSERT INTO skin_statuses (account_id, skin_id, status)
                   VALUES (?, ?, ?)
                   ON CONFLICT(account_id, skin_id)
                   DO UPDATE SET status = excluded.status""",
                (account_id, skin_id, status.value),
            )

    def skin_status(self, account_id: str, skin_id: int) -> SkinStatus:
        row = self.connection.execute(
            "SELECT status FROM skin_statuses WHERE account_id = ? AND skin_id = ?",
            (account_id, skin_id),
        ).fetchone()
        return SkinStatus(row["status"]) if row else SkinStatus.NOT_OWNED
