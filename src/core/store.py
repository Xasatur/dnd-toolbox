"""Small SQLite-backed store for the local compendium and encounter state."""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from pathlib import Path
from typing import Any


def _database_path() -> Path:
    configured = os.getenv("DND_TOOLBOX_DB")
    path = (
        Path(configured)
        if configured
        else Path(__file__).resolve().parents[2] / "data" / "dnd_toolbox.sqlite3"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def connect() -> sqlite3.Connection:
    connection = sqlite3.connect(_database_path())
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS monsters (
            id TEXT PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
            data TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS encounters (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, round INTEGER NOT NULL DEFAULT 1,
            turn_index INTEGER NOT NULL DEFAULT 0, participants TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    return connection


def decode(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    data = json.loads(row["data"])
    data["id"] = row["id"]
    return data


def list_monsters(query: str | None = None) -> list[dict[str, Any]]:
    with connect() as db:
        if query:
            rows = db.execute(
                "SELECT * FROM monsters WHERE name LIKE ? ORDER BY name",
                (f"%{query}%",),
            ).fetchall()
        else:
            rows = db.execute("SELECT * FROM monsters ORDER BY name").fetchall()
        return [decode(row) for row in rows]


def get_monster(monster_id: str) -> dict[str, Any] | None:
    with connect() as db:
        return decode(
            db.execute("SELECT * FROM monsters WHERE id = ?", (monster_id,)).fetchone()
        )


def save_monster(data: dict[str, Any], monster_id: str | None = None) -> dict[str, Any]:
    monster_id = monster_id or str(uuid.uuid4())
    payload = {key: value for key, value in data.items() if key != "id"}
    with connect() as db:
        db.execute(
            "INSERT INTO monsters (id, name, data) VALUES (?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET name=excluded.name, data=excluded.data",
            (monster_id, payload["name"], json.dumps(payload)),
        )
    return {"id": monster_id, **payload}


def delete_monster(monster_id: str) -> bool:
    with connect() as db:
        cursor = db.execute("DELETE FROM monsters WHERE id = ?", (monster_id,))
        return cursor.rowcount > 0


def list_encounters() -> list[dict[str, Any]]:
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM encounters ORDER BY created_at DESC"
        ).fetchall()
        return [_encounter(row) for row in rows]


def get_encounter(encounter_id: str) -> dict[str, Any] | None:
    with connect() as db:
        row = db.execute(
            "SELECT * FROM encounters WHERE id = ?", (encounter_id,)
        ).fetchone()
        return _encounter(row) if row else None


def _encounter(row: sqlite3.Row) -> dict[str, Any]:
    participants = json.loads(row["participants"])
    for participant in participants:
        if "resource_max" not in participant:
            monster = participant.get("monster") or {}
            legendary = 3 if monster.get("legendary_actions") else 0
            participant["resource_max"] = {
                "action": 1,
                "bonus_action": 1,
                "reaction": 1,
                "legendary_action": legendary,
            }
        participant.setdefault("resources", participant["resource_max"].copy())
    participants.sort(key=lambda item: (-item["initiative"], item["name"].casefold()))
    return {
        "id": row["id"],
        "name": row["name"],
        "round": row["round"],
        "turn_index": row["turn_index"],
        "participants": participants,
        "active_participant": (
            participants[row["turn_index"]]["id"] if participants else None
        ),
    }


def save_encounter(
    data: dict[str, Any], encounter_id: str | None = None
) -> dict[str, Any]:
    encounter_id = encounter_id or str(uuid.uuid4())
    participants = data.get("participants", [])
    active_id = data.get("active_participant")
    if active_id is None and participants:
        old_index = min(data.get("turn_index", 0), len(participants) - 1)
        active_id = participants[old_index]["id"]
    participants.sort(key=lambda item: (-item["initiative"], item["name"].casefold()))
    turn_index = next(
        (index for index, item in enumerate(participants) if item["id"] == active_id), 0
    )
    if not active_id:
        turn_index = min(data.get("turn_index", 0), max(len(participants) - 1, 0))
    with connect() as db:
        db.execute(
            "INSERT INTO encounters (id, name, round, turn_index, participants) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET name=excluded.name, round=excluded.round, "
            "turn_index=excluded.turn_index, participants=excluded.participants",
            (
                encounter_id,
                data["name"],
                data.get("round", 1),
                turn_index,
                json.dumps(participants),
            ),
        )
    return get_encounter(encounter_id)


def delete_encounter(encounter_id: str) -> bool:
    with connect() as db:
        cursor = db.execute("DELETE FROM encounters WHERE id = ?", (encounter_id,))
        return cursor.rowcount > 0
