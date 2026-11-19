"""Validated HTTP API for the compendium, encounters, spells, and loot."""

from __future__ import annotations

import uuid
import sqlite3
import random
import re
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from src.core import store
from src.core.combat import load_monsters
from src.core.looter import get_loot_by_rarity
from src.core.spellbook import (
    filter_by_class,
    filter_by_level,
    filter_by_school,
    search_by_name,
)
from src.core.srd import (
    SrdApiError,
    get_monster as get_srd_monster,
    search_monsters as search_srd_monsters,
)

app = FastAPI(
    title="DM Toolbox API",
    description="Local-first monster compendium and encounter tracker.",
    version="1.0.0",
)


class Damage(BaseModel):
    dice: str = Field(
        min_length=3,
        max_length=32,
        pattern=r"^\d{1,3}d\d{1,4}(?:[+-]\d{1,5})?$",
    )
    damage_type: str = Field(default="damage", max_length=40)


class Action(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=4000)
    kind: str = Field(default="action", max_length=40)
    attack_bonus: int | None = Field(default=None, ge=-20, le=40)
    damage: list["Damage"] = Field(default_factory=list)
    cost: int = Field(default=1, ge=1, le=3)


class Monster(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    size: str = Field(default="Unknown", max_length=40)
    creature_type: str = Field(default="Unknown", max_length=80)
    alignment: str = Field(default="Unspecified", max_length=80)
    armor_class: int = Field(ge=0, le=50)
    hit_points: int = Field(gt=0, le=100000)
    speed: str = Field(default="30 ft.", max_length=120)
    challenge_rating: str = Field(default="Unknown", max_length=20)
    source: str = Field(default="User provided", min_length=1, max_length=160)
    license: str = Field(default="User provided", min_length=1, max_length=240)
    attribution: str = Field(default="", max_length=2000)
    icon: str = Field(default="🐉", max_length=12)
    abilities: dict[str, int] = Field(default_factory=dict)
    traits: list[Action] = Field(default_factory=list)
    actions: list[Action] = Field(default_factory=list)
    reactions: list[Action] = Field(default_factory=list)
    legendary_actions: list[Action] = Field(default_factory=list)


class MonsterBundle(BaseModel):
    source: str = Field(min_length=1, max_length=160)
    license: str = Field(min_length=1, max_length=240)
    monsters: list[Monster] = Field(min_length=1, max_length=1000)


class EncounterCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class ParticipantCreate(BaseModel):
    monster_id: str | None = None
    name: str = Field(min_length=1, max_length=120)
    initiative: int = Field(default=0, ge=-100, le=100)
    max_hp: int = Field(default=10, gt=0, le=100000)
    armor_class: int | None = Field(default=None, ge=0, le=50)


class MapPosition(BaseModel):
    x: int = Field(ge=-100000, le=100000)
    y: int = Field(ge=-100000, le=100000)
    feet_per_cell: float = Field(default=5, gt=0, le=100)
    grid_type: str = Field(default="square", pattern="^square$")


class ParticipantUpdate(BaseModel):
    initiative: int | None = Field(default=None, ge=-100, le=100)
    current_hp: int | None = Field(default=None, ge=0, le=100000)
    max_hp: int | None = Field(default=None, gt=0, le=100000)
    armor_class: int | None = Field(default=None, ge=0, le=50)
    conditions: list[str] | None = None
    notes: str | None = Field(default=None, max_length=2000)
    map_position: MapPosition | None = None


class ActionRollRequest(BaseModel):
    collection: str = Field(pattern="^(actions|reactions|legendary_actions)$")
    action_index: int = Field(ge=0, le=100)
    target_ac: int | None = Field(default=None, ge=0, le=50)
    target_name: str | None = Field(default=None, max_length=120)


def _action_resource(kind: str) -> str:
    normalized = kind.casefold().replace(" ", "_").replace("-", "_")
    if "legendary" in normalized:
        return "legendary_action"
    if "bonus" in normalized:
        return "bonus_action"
    if "reaction" in normalized:
        return "reaction"
    return "action"


def _roll_dice(expression: str, critical: bool = False) -> dict[str, Any]:
    match = re.fullmatch(r"(\d{1,3})d(\d{1,4})([+-]\d{1,5})?", expression.strip())
    if not match:
        raise HTTPException(422, f"Unsupported damage dice: {expression}")
    count, sides, modifier = match.groups()
    count, sides, modifier = int(count), int(sides), int(modifier or 0)
    if count < 1 or sides < 2:
        raise HTTPException(422, f"Invalid damage dice: {expression}")
    if critical:
        count *= 2
    rolls = [random.randint(1, sides) for _ in range(count)]
    total = sum(rolls) + modifier
    return {
        "expression": expression,
        "rolls": rolls,
        "modifier": modifier,
        "total": total,
    }


@app.get("/")
def root() -> dict[str, str]:
    return {"message": "DM Toolbox API", "docs": "/docs"}


@app.get("/api/monsters")
def get_monsters(q: str | None = Query(default=None, max_length=120)) -> dict[str, Any]:
    return {"monsters": store.list_monsters(q)}


@app.get("/api/legacy-monsters")
def get_legacy_monsters() -> dict[str, Any]:
    """Expose old code-defined monsters for reference; imports remain data-only."""
    return {
        "monsters": [
            {"name": cls().name, "icon": cls().icon, "source": "Legacy toolbox"}
            for cls, _ in load_monsters()
        ]
    }


@app.get("/api/monsters/{monster_id}")
def get_monster(monster_id: str) -> dict[str, Any]:
    monster = store.get_monster(monster_id)
    if monster is None:
        raise HTTPException(404, "Monster not found")
    return monster


@app.post("/api/monsters/import")
def import_monsters(bundle: MonsterBundle) -> dict[str, Any]:
    existing_names = {monster["name"].casefold() for monster in store.list_monsters()}
    incoming_names = [monster.name.casefold() for monster in bundle.monsters]
    if len(incoming_names) != len(set(incoming_names)) or existing_names.intersection(
        incoming_names
    ):
        raise HTTPException(
            409, "A creature with that name is already in the compendium"
        )
    imported = []
    try:
        for entry in bundle.monsters:
            data = entry.model_dump()
            data["source"] = bundle.source
            data["license"] = bundle.license
            imported.append(store.save_monster(data))
    except sqlite3.IntegrityError as error:
        raise HTTPException(
            409, "A creature with that name is already in the compendium"
        ) from error
    return {"imported": len(imported), "monsters": imported}


@app.delete("/api/monsters/{monster_id}")
def remove_monster(monster_id: str) -> dict[str, bool]:
    if not store.delete_monster(monster_id):
        raise HTTPException(404, "Monster not found")
    return {"deleted": True}


@app.get("/api/sources/srd/monsters")
def search_srd(q: str = Query(min_length=2, max_length=120)) -> dict[str, Any]:
    try:
        return {"source": "2014 SRD", "results": search_srd_monsters(q)}
    except SrdApiError as error:
        raise HTTPException(502, str(error)) from error


@app.post("/api/sources/srd/monsters/{slug}")
def import_srd_monster(slug: str) -> dict[str, Any]:
    try:
        data = get_srd_monster(slug)
    except SrdApiError as error:
        raise HTTPException(502, str(error)) from error
    if any(
        item["name"].casefold() == data["name"].casefold()
        for item in store.list_monsters()
    ):
        raise HTTPException(
            409, "A creature with that name is already in the compendium"
        )
    return store.save_monster(data)


@app.get("/api/encounters")
def get_encounters() -> dict[str, Any]:
    return {"encounters": store.list_encounters()}


@app.post("/api/encounters")
def create_encounter(payload: EncounterCreate) -> dict[str, Any]:
    return store.save_encounter({"name": payload.name, "participants": []})


@app.get("/api/encounters/{encounter_id}")
def get_encounter(encounter_id: str) -> dict[str, Any]:
    encounter = store.get_encounter(encounter_id)
    if encounter is None:
        raise HTTPException(404, "Encounter not found")
    return encounter


@app.post("/api/encounters/{encounter_id}/participants")
def add_participant(encounter_id: str, payload: ParticipantCreate) -> dict[str, Any]:
    encounter = store.get_encounter(encounter_id)
    if encounter is None:
        raise HTTPException(404, "Encounter not found")
    monster = store.get_monster(payload.monster_id) if payload.monster_id else None
    if payload.monster_id and monster is None:
        raise HTTPException(404, "Monster not found")
    data = payload.model_dump()
    if monster:
        data.update(
            {
                "name": monster["name"],
                "max_hp": monster["hit_points"],
                "armor_class": monster["armor_class"],
            }
        )
        data["monster"] = monster
    data.update(
        {
            "id": str(uuid.uuid4()),
            "current_hp": data["max_hp"],
            "conditions": [],
            "notes": "",
        }
    )
    legendary_budget = 3 if monster and monster.get("legendary_actions") else 0
    data["resource_max"] = {
        "action": 1,
        "bonus_action": 1,
        "reaction": 1,
        "legendary_action": legendary_budget,
    }
    data["resources"] = data["resource_max"].copy()
    encounter["participants"].append(data)
    return store.save_encounter(encounter, encounter_id)


@app.patch("/api/encounters/{encounter_id}/participants/{participant_id}")
def update_participant(
    encounter_id: str, participant_id: str, patch: ParticipantUpdate
) -> dict[str, Any]:
    encounter = store.get_encounter(encounter_id)
    if encounter is None:
        raise HTTPException(404, "Encounter not found")
    participant = next(
        (p for p in encounter["participants"] if p["id"] == participant_id), None
    )
    if participant is None:
        raise HTTPException(404, "Participant not found")
    participant.update(patch.model_dump(exclude_unset=True))
    if (
        "max_hp" in patch.model_fields_set
        and "current_hp" not in patch.model_fields_set
    ):
        participant["current_hp"] = min(
            participant["current_hp"], participant["max_hp"]
        )
    if participant["current_hp"] > participant["max_hp"]:
        participant["current_hp"] = participant["max_hp"]
    return store.save_encounter(encounter, encounter_id)


@app.delete("/api/encounters/{encounter_id}/participants/{participant_id}")
def remove_participant(encounter_id: str, participant_id: str) -> dict[str, Any]:
    encounter = store.get_encounter(encounter_id)
    if encounter is None:
        raise HTTPException(404, "Encounter not found")
    encounter["participants"] = [
        p for p in encounter["participants"] if p["id"] != participant_id
    ]
    return store.save_encounter(encounter, encounter_id)


@app.post("/api/encounters/{encounter_id}/next-turn")
def next_turn(encounter_id: str) -> dict[str, Any]:
    encounter = store.get_encounter(encounter_id)
    if encounter is None:
        raise HTTPException(404, "Encounter not found")
    if encounter["participants"]:
        previous_round = encounter["round"]
        encounter["turn_index"] += 1
        if encounter["turn_index"] >= len(encounter["participants"]):
            encounter["turn_index"] = 0
            encounter["round"] += 1
        encounter.pop("active_participant", None)
        if encounter["round"] > previous_round:
            for participant in encounter["participants"]:
                participant["resources"] = participant["resource_max"].copy()
    return store.save_encounter(encounter, encounter_id)


@app.post(
    "/api/encounters/{encounter_id}/participants/{participant_id}/resources/{resource}"
)
def spend_resource(
    encounter_id: str, participant_id: str, resource: str
) -> dict[str, Any]:
    if resource not in {"action", "bonus_action", "reaction", "legendary_action"}:
        raise HTTPException(422, "Unknown action resource")
    encounter = store.get_encounter(encounter_id)
    if encounter is None:
        raise HTTPException(404, "Encounter not found")
    participant = next(
        (item for item in encounter["participants"] if item["id"] == participant_id),
        None,
    )
    if participant is None:
        raise HTTPException(404, "Combatant not found")
    if participant["resources"][resource] < 1:
        raise HTTPException(
            409, f"No {resource.replace('_', ' ')} remaining this round"
        )
    participant["resources"][resource] -= 1
    return store.save_encounter(encounter, encounter_id)


@app.post("/api/encounters/{encounter_id}/participants/{participant_id}/roll")
def roll_action(
    encounter_id: str, participant_id: str, payload: ActionRollRequest
) -> dict[str, Any]:
    encounter = store.get_encounter(encounter_id)
    if encounter is None:
        raise HTTPException(404, "Encounter not found")
    participant = next(
        (item for item in encounter["participants"] if item["id"] == participant_id),
        None,
    )
    if participant is None:
        raise HTTPException(404, "Combatant not found")
    monster = participant.get("monster")
    if not monster:
        raise HTTPException(400, "This combatant has no imported monster stat block")
    actions = monster.get(payload.collection, [])
    if payload.action_index >= len(actions):
        raise HTTPException(404, "Action not found")
    action = actions[payload.action_index]
    resource = (
        "legendary_action"
        if payload.collection == "legendary_actions"
        else (
            "reaction"
            if payload.collection == "reactions"
            else _action_resource(action.get("kind", "action"))
        )
    )
    cost = int(action.get("cost", 1)) if resource == "legendary_action" else 1
    if participant["resources"][resource] < cost:
        raise HTTPException(409, f"Not enough {resource.replace('_', ' ')} tokens")

    attack = None
    critical = False
    hit = None
    if action.get("attack_bonus") is not None:
        d20 = random.randint(1, 20)
        total = d20 + action["attack_bonus"]
        critical = d20 == 20
        hit = (
            True
            if critical
            else (
                False
                if d20 == 1
                else (
                    total >= payload.target_ac
                    if payload.target_ac is not None
                    else None
                )
            )
        )
        attack = {
            "d20": d20,
            "bonus": action["attack_bonus"],
            "total": total,
            "target_ac": payload.target_ac,
            "target_name": payload.target_name,
            "hit": hit,
            "critical": critical,
        }

    damage_results = []
    if hit is not False:
        for damage in action.get("damage", []):
            rolled = _roll_dice(damage["dice"], critical=critical)
            rolled["damage_type"] = damage.get("damage_type", "damage")
            damage_results.append(rolled)

    participant["resources"][resource] -= cost
    updated = store.save_encounter(encounter, encounter_id)
    return {
        "action": action["name"],
        "attack": attack,
        "damage": damage_results,
        "resource": resource,
        "spent": cost,
        "encounter": updated,
    }


@app.delete("/api/encounters/{encounter_id}")
def remove_encounter(encounter_id: str) -> dict[str, bool]:
    if not store.delete_encounter(encounter_id):
        raise HTTPException(404, "Encounter not found")
    return {"deleted": True}


@app.get("/spells")
def get_spells(
    name: str | None = None,
    level: str | None = None,
    klass: str | None = None,
    school: str | None = None,
) -> dict[str, Any]:
    if name:
        spell = search_by_name(name)
        return {"spells": [spell] if spell else []}
    if level:
        return {"spells": filter_by_level(level)}
    if klass:
        return {"spells": filter_by_class(klass)}
    if school:
        return {"spells": filter_by_school(school)}
    return {"spells": []}


@app.get("/loot")
def get_loot(
    rarity: str = "common", amount: int = Query(default=1, ge=1, le=100)
) -> dict[str, Any]:
    try:
        return {"rarity": rarity, "items": get_loot_by_rarity(rarity, amount)}
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@app.get("/monsters")
def legacy_monster_list() -> dict[str, Any]:
    return get_legacy_monsters()
