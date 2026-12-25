"""Read and write versioned collection files."""

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from app.models.collection import AccountType, SkinStatus
from app.models.sharing import SharedAccount, SharedCollection
from app.models.skin_sets import SetMember, SetSource, SkinSet
from app.storage.collection_store import CollectionStore

FORMAT_VERSION = 1


class SharingError(ValueError):
    """A collection file cannot be used."""


def export_collections(store: CollectionStore, account_ids: list[str], path: Path) -> None:
    if not account_ids or len(set(account_ids)) != len(account_ids):
        raise SharingError("Select one or more distinct personal accounts.")
    accounts = []
    relevant_skins = set()
    for account_id in account_ids:
        account = store.get_account(account_id)
        if account is None or account.type != AccountType.PERSONAL:
            raise SharingError("Only personal accounts can be exported.")
        champions, skins = store.collection_records(account_id)
        relevant_skins.update(key for key, status in skins.items() if status != SkinStatus.NOT_OWNED)
        accounts.append({
            "id": account.id,
            "display_name": account.display_name,
            "champion_ownership": [
                {"champion_id": key, "owned": value} for key, value in sorted(champions.items())
            ],
            "skin_statuses": [
                {"skin_id": key, "status": value.value} for key, value in sorted(skins.items())
            ],
        })
    sets = [
        {"id": skin_set.id, "name": skin_set.name,
         "members": [asdict(member) for member in skin_set.members]}
        for skin_set in store.skin_sets.list_sets()
        if skin_set.source == SetSource.CUSTOM
        and any(member.skin_id in relevant_skins for member in skin_set.members)
    ]
    payload = {"format_version": FORMAT_VERSION, "accounts": accounts, "custom_skin_sets": sets}
    try:
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError as error:
        raise SharingError(f"Could not write collection file: {error}") from error


def _identifier(value: Any) -> int:
    if type(value) is not int or not 0 <= value <= 2**63 - 1:
        raise SharingError("Champion and skin IDs must be nonnegative integers.")
    return value


def _text(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SharingError("Account identifiers and names must be nonempty strings.")
    return value.strip()


def read_collections(path: Path) -> list[SharedAccount]:
    return read_shared_collection(path).accounts


def read_shared_collection(path: Path) -> SharedCollection:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as error:
        raise SharingError(f"Could not read collection JSON: {error}") from error
    if not isinstance(data, dict) or type(data.get("format_version")) is not int:
        raise SharingError("Missing or invalid export format version.")
    if data["format_version"] != FORMAT_VERSION:
        raise SharingError(f"Unsupported export format version {data['format_version']}.")
    raw_sets = data.get("custom_skin_sets", [])
    if not isinstance(raw_sets, list):
        raise SharingError("Invalid custom skin-set definitions.")
    records = data.get("accounts")
    if not isinstance(records, list) or not records:
        raise SharingError("The file must contain at least one account.")
    result = []
    seen = set()
    try:
        for record in records:
            source_id = _text(record["id"])
            name = _text(record["display_name"])
            if source_id in seen:
                raise SharingError("The file contains duplicate account identifiers.")
            seen.add(source_id)
            champions = {}
            skins = {}
            if not isinstance(record["champion_ownership"], list) or not isinstance(record["skin_statuses"], list):
                raise SharingError("Invalid collection records.")
            for item in record["champion_ownership"]:
                key = _identifier(item["champion_id"])
                if type(item["owned"]) is not bool or key in champions:
                    raise SharingError("Invalid or duplicate champion ownership.")
                champions[key] = item["owned"]
            for item in record["skin_statuses"]:
                key = _identifier(item["skin_id"])
                if key in skins:
                    raise SharingError("Duplicate skin status.")
                skins[key] = SkinStatus(item["status"])
            result.append(SharedAccount(source_id, name, champions, skins))
    except (KeyError, TypeError, ValueError) as error:
        if isinstance(error, SharingError):
            raise
        raise SharingError("Invalid collection records or skin status.") from error
    sets = []
    set_ids = set()
    try:
        for item in raw_sets:
            set_id, name = _text(item["id"]), _text(item["name"])
            if set_id in set_ids or not isinstance(item["members"], list):
                raise SharingError("Invalid or duplicate skin set.")
            set_ids.add(set_id)
            members = []
            skin_ids = set()
            for member in item["members"]:
                skin_id = _identifier(member["skin_id"])
                if skin_id in skin_ids:
                    raise SharingError("Duplicate skin in set.")
                skin_ids.add(skin_id)
                members.append(SetMember(
                    _identifier(member["champion_id"]), _text(member["champion_key"]),
                    _text(member["champion_name"]), skin_id, _text(member["skin_name"]),
                ))
            sets.append(SkinSet(set_id, name, tuple(members)))
    except (KeyError, TypeError, ValueError) as error:
        if isinstance(error, SharingError):
            raise
        raise SharingError("Invalid custom skin-set definitions.") from error
    return SharedCollection(result, sets)
