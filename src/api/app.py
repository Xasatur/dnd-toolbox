"""Validated HTTP API for the compendium, encounters, spells, and loot."""

from __future__ import annotations

import uuid
import sqlite3
import random
import re
import os
import base64
from io import BytesIO
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError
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
from src.battlevision.detector import load_screenshot
from src.battlevision.models import GridCalibration
from src.battlevision.terrain import analyze_terrain, suggested_blocked_cells

app = FastAPI(
    title="DM Toolbox API",
    description="Local-first monster compendium and encounter tracker.",
    version="1.0.0",
)
_owlbear_scene_snapshot: dict[str, Any] | None = None
MONSTER_IMAGE_DIR = Path(__file__).resolve().parents[2] / "data" / "monster_images"
MAX_MONSTER_IMAGE_BYTES = 8 * 1024 * 1024
IMAGE_TYPES = {
    "image/png": (".png", "PNG"),
    "image/jpeg": (".jpg", "JPEG"),
    "image/webp": (".webp", "WEBP"),
}

_cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "TOOLBOX_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Content-Type"],
)


class OwlbearTokenSnapshot(BaseModel):
    id: str = Field(min_length=1, max_length=160)
    name: str = Field(min_length=1, max_length=160)
    participant_id: str | None = Field(default=None, max_length=160)
    grid_x: int = Field(ge=-100000, le=100000)
    grid_y: int = Field(ge=-100000, le=100000)
    pixel_x: float = Field(ge=-1000000, le=1000000)
    pixel_y: float = Field(ge=-1000000, le=1000000)


class OwlbearWallSnapshot(BaseModel):
    x1: float = Field(ge=-1000000, le=1000000)
    y1: float = Field(ge=-1000000, le=1000000)
    x2: float = Field(ge=-1000000, le=1000000)
    y2: float = Field(ge=-1000000, le=1000000)


class OwlbearSceneSnapshot(BaseModel):
    scene_name: str = Field(default="Owlbear scene", max_length=160)
    map_id: str = Field(default="", max_length=160)
    image_name: str = Field(default="Owlbear map", max_length=160)
    image_base64: str = Field(min_length=1, max_length=15_000_000)
    image_grid_dpi: float = Field(gt=0, le=10000)
    image_grid_offset_x: float = Field(ge=-100000, le=100000)
    image_grid_offset_y: float = Field(ge=-100000, le=100000)
    image_width: int = Field(gt=0, le=30000)
    image_height: int = Field(gt=0, le=30000)
    feet_per_cell: float = Field(default=5, gt=0, le=100)
    tokens: list[OwlbearTokenSnapshot] = Field(default_factory=list, max_length=300)
    walls: list[OwlbearWallSnapshot] = Field(default_factory=list, max_length=5000)


class OwlbearScenePositions(BaseModel):
    tokens: list[OwlbearTokenSnapshot] = Field(default_factory=list, max_length=300)
    walls: list[OwlbearWallSnapshot] | None = Field(default=None, max_length=5000)


class OwlbearGridCell(BaseModel):
    x: int = Field(ge=-100000, le=100000)
    y: int = Field(ge=-100000, le=100000)


class OwlbearObstacleReview(BaseModel):
    snapshot_id: str = Field(min_length=1, max_length=80)
    cells: list[OwlbearGridCell] = Field(default_factory=list, max_length=40)


class Damage(BaseModel):
    dice: str = Field(
        min_length=3,
        max_length=32,
        pattern=r"^\d{1,3}d\d{1,4}(?:[+-]\d{1,5})?$",
    )
    damage_type: str = Field(default="damage", max_length=40)


class MultiattackStep(BaseModel):
    action: str = Field(min_length=1, max_length=120)
    count: int = Field(default=1, ge=1, le=10)


class Action(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=4000)
    kind: str = Field(default="action", max_length=40)
    attack_bonus: int | None = Field(default=None, ge=-20, le=40)
    damage: list["Damage"] = Field(default_factory=list)
    cost: int = Field(default=1, ge=1, le=3)
    # The full sequence resolves as one use of the parent action.
    multiattack: list[MultiattackStep] = Field(default_factory=list, max_length=10)
    recharge_on: list[Annotated[int, Field(ge=1, le=6)]] = Field(
        default_factory=list, max_length=6
    )


class Monster(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    size: str = Field(default="Unknown", max_length=40)
    creature_type: str = Field(default="Unknown", max_length=80)
    alignment: str = Field(default="Unspecified", max_length=80)
    armor_class: int = Field(ge=0, le=50)
    hit_points: int = Field(gt=0, le=100000)
    speed: str = Field(default="30 ft.", max_length=120)
    challenge_rating: str = Field(default="Unknown", max_length=20)
    description: str = Field(default="", max_length=5000)
    saving_throws: str = Field(default="", max_length=200)
    skills: str = Field(default="", max_length=300)
    condition_immunities: str = Field(default="", max_length=300)
    senses: str = Field(default="", max_length=300)
    languages: str = Field(default="", max_length=300)
    source: str = Field(default="User provided", min_length=1, max_length=160)
    license: str = Field(default="User provided", min_length=1, max_length=240)
    attribution: str = Field(default="", max_length=2000)
    combat_behavior: str = Field(default="", max_length=4000)
    image_url: str | None = Field(default=None, max_length=500)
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
    swarm_count: int = Field(default=1, ge=1, le=50)


class MapPosition(BaseModel):
    x: float = Field(ge=-100000, le=100000)
    y: float = Field(ge=-100000, le=100000)
    feet_per_cell: float = Field(default=5, gt=0, le=100)
    grid_type: str = Field(default="square", pattern="^square$")


class ParticipantUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    initiative: int | None = Field(default=None, ge=-100, le=100)
    current_hp: int | None = Field(default=None, ge=0, le=100000)
    max_hp: int | None = Field(default=None, gt=0, le=100000)
    armor_class: int | None = Field(default=None, ge=0, le=50)
    conditions: list[str] | None = None
    notes: str | None = Field(default=None, max_length=2000)
    combat_behavior: str | None = Field(default=None, max_length=4000)
    aura_recipients: list[str] | None = None
    map_position: MapPosition | None = None


class SwarmMemberUpdate(BaseModel):
    current_hp: int = Field(ge=0, le=100000)
    max_hp: int = Field(gt=0, le=100000)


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


def _initial_recharge_tokens(monster: dict[str, Any] | None) -> dict[str, bool]:
    tokens = {}
    if monster:
        for collection in ("actions", "reactions", "legendary_actions"):
            for index, action in enumerate(monster.get(collection, [])):
                if action.get("recharge_on"):
                    tokens[f"{collection}:{index}"] = True
    return tokens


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


@app.get("/api/monsters/{monster_id}/image")
def get_monster_image(monster_id: str) -> FileResponse:
    monster = store.get_monster(monster_id)
    if monster is None:
        raise HTTPException(404, "Monster not found")
    filename = monster.get("image_path")
    if not filename or Path(filename).name != filename:
        raise HTTPException(404, "Monster portrait not found")
    image_path = MONSTER_IMAGE_DIR / filename
    if not image_path.is_file():
        raise HTTPException(404, "Monster portrait not found")
    media_type = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }.get(image_path.suffix.lower(), "application/octet-stream")
    return FileResponse(image_path, media_type=media_type)


@app.put("/api/monsters/{monster_id}/image")
async def upload_monster_image(monster_id: str, request: Request) -> dict[str, Any]:
    monster = store.get_monster(monster_id)
    if monster is None:
        raise HTTPException(404, "Monster not found")
    content_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    image_type = IMAGE_TYPES.get(content_type)
    if image_type is None:
        raise HTTPException(415, "Use a PNG, JPEG, or WebP image")
    try:
        content_length = int(request.headers.get("content-length", "0"))
    except ValueError as error:
        raise HTTPException(400, "Invalid image content length") from error
    if content_length > MAX_MONSTER_IMAGE_BYTES:
        raise HTTPException(413, "Portraits must be 8 MB or smaller")
    image_bytes = await request.body()
    if not image_bytes or len(image_bytes) > MAX_MONSTER_IMAGE_BYTES:
        raise HTTPException(413, "Portraits must be between 1 byte and 8 MB")
    extension, expected_format = image_type
    try:
        with Image.open(BytesIO(image_bytes)) as image:
            if image.format != expected_format:
                raise HTTPException(415, "Image format does not match its content type")
            if image.width * image.height > 30_000_000:
                raise HTTPException(413, "Portraits must be 30 megapixels or smaller")
            image.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as error:
        raise HTTPException(415, "The uploaded file is not a valid image") from error

    MONSTER_IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}{extension}"
    (MONSTER_IMAGE_DIR / filename).write_bytes(image_bytes)
    previous = monster.get("image_path")
    monster["image_path"] = filename
    monster["image_url"] = f"/api/monsters/{monster_id}/image"
    updated = store.save_monster(monster, monster_id)
    if previous and Path(previous).name == previous:
        (MONSTER_IMAGE_DIR / previous).unlink(missing_ok=True)
    return updated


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
    monster = store.get_monster(monster_id)
    if monster is None or not store.delete_monster(monster_id):
        raise HTTPException(404, "Monster not found")
    filename = monster.get("image_path")
    if filename and Path(filename).name == filename:
        (MONSTER_IMAGE_DIR / filename).unlink(missing_ok=True)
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


@app.post("/api/battlevision/owlbear-scene")
def receive_owlbear_scene(snapshot: OwlbearSceneSnapshot) -> dict[str, Any]:
    """Keep the latest local Owlbear map snapshot available to BattleVision."""
    global _owlbear_scene_snapshot
    _owlbear_scene_snapshot = snapshot.model_dump()
    _owlbear_scene_snapshot["snapshot_id"] = uuid.uuid4().hex
    _owlbear_scene_snapshot["positions_version"] = 0
    _owlbear_scene_snapshot["obstruction_suggestions"] = []
    _owlbear_scene_snapshot["confirmed_obstacles"] = []
    return {
        "ok": True,
        "scene_name": snapshot.scene_name,
        "snapshot_id": _owlbear_scene_snapshot["snapshot_id"],
        "tokens": len(snapshot.tokens),
        "walls": len(snapshot.walls),
    }


@app.get("/api/battlevision/owlbear-scene")
def get_owlbear_scene() -> dict[str, Any]:
    if _owlbear_scene_snapshot is None:
        return {"scene": None}
    metadata = {key: value for key, value in _owlbear_scene_snapshot.items() if key != "image_base64"}
    return {"scene": metadata}


@app.get("/api/battlevision/owlbear-scene/image")
def get_owlbear_scene_image() -> dict[str, str]:
    if _owlbear_scene_snapshot is None:
        raise HTTPException(404, "No Owlbear map has been sent to BattleVision")
    return {
        "snapshot_id": _owlbear_scene_snapshot["snapshot_id"],
        "image_base64": _owlbear_scene_snapshot["image_base64"],
    }


@app.post("/api/battlevision/owlbear-scene/obstacles/suggest")
def suggest_owlbear_obstacles() -> dict[str, Any]:
    """Analyze the active map once and return a short, reviewable candidate list."""
    if _owlbear_scene_snapshot is None:
        raise HTTPException(404, "Send an Owlbear map to BattleVision first")
    try:
        image_bytes = base64.b64decode(
            _owlbear_scene_snapshot["image_base64"], validate=True
        )
        image = load_screenshot(
            image_bytes, _owlbear_scene_snapshot.get("image_name", "map.jpg")
        )
        grid = GridCalibration(
            cell_size_pixels=float(_owlbear_scene_snapshot["image_grid_dpi"]),
            origin_x=float(_owlbear_scene_snapshot["image_grid_offset_x"]),
            origin_y=float(_owlbear_scene_snapshot["image_grid_offset_y"]),
            feet_per_cell=float(_owlbear_scene_snapshot["feet_per_cell"]),
        )
        cells, _palette = analyze_terrain(image, grid, cluster_count=4)
        suggested, threshold = suggested_blocked_cells(cells)
    except (ValueError, KeyError, TypeError) as error:
        raise HTTPException(422, f"Could not analyze map obstacles: {error}") from error

    occupied = {
        (int(token["grid_x"]), int(token["grid_y"]))
        for token in _owlbear_scene_snapshot["tokens"]
    }
    by_position = {(cell["x"], cell["y"]): cell for cell in cells}
    candidates = [
        {
            "x": x,
            "y": y,
            "edge_density": by_position[(x, y)]["edge_density"],
        }
        for x, y in suggested
        if (x, y) not in occupied
    ]
    candidates.sort(key=lambda cell: (-cell["edge_density"], cell["y"], cell["x"]))
    candidates = candidates[:40]
    _owlbear_scene_snapshot["obstruction_suggestions"] = candidates
    return {
        "snapshot_id": _owlbear_scene_snapshot["snapshot_id"],
        "suggestions": candidates,
        "threshold": threshold,
        "candidate_limit": 40,
        "confirmed_obstacles": _owlbear_scene_snapshot["confirmed_obstacles"],
    }


@app.patch("/api/battlevision/owlbear-scene/obstacles")
def confirm_owlbear_obstacles(review: OwlbearObstacleReview) -> dict[str, Any]:
    """Keep DM-confirmed obstruction cells with the current in-memory map snapshot."""
    if _owlbear_scene_snapshot is None:
        raise HTTPException(404, "Send an Owlbear map to BattleVision first")
    if review.snapshot_id != _owlbear_scene_snapshot["snapshot_id"]:
        raise HTTPException(409, "The active Owlbear map changed; analyze it again")
    suggested = {
        (int(cell["x"]), int(cell["y"]))
        for cell in _owlbear_scene_snapshot.get("obstruction_suggestions", [])
    }
    confirmed = {(cell.x, cell.y) for cell in review.cells}
    if not confirmed.issubset(suggested):
        raise HTTPException(422, "Only cells from the current suggestions can be confirmed")
    _owlbear_scene_snapshot["confirmed_obstacles"] = [
        {"x": x, "y": y} for x, y in sorted(confirmed, key=lambda cell: (cell[1], cell[0]))
    ]
    return {
        "ok": True,
        "confirmed_obstacles": _owlbear_scene_snapshot["confirmed_obstacles"],
    }


@app.patch("/api/battlevision/owlbear-scene")
def update_owlbear_positions(update: OwlbearScenePositions) -> dict[str, Any]:
    if _owlbear_scene_snapshot is None:
        raise HTTPException(404, "Send the Owlbear map to BattleVision first")
    new_tokens = [item.model_dump() for item in update.tokens]
    changed = new_tokens != _owlbear_scene_snapshot["tokens"]
    _owlbear_scene_snapshot["tokens"] = new_tokens
    if update.walls is not None:
        new_walls = [item.model_dump() for item in update.walls]
        changed = changed or new_walls != _owlbear_scene_snapshot["walls"]
        _owlbear_scene_snapshot["walls"] = new_walls
    if changed:
        _owlbear_scene_snapshot["positions_version"] += 1
    return {
        "ok": True,
        "tokens": len(update.tokens),
        "positions_version": _owlbear_scene_snapshot["positions_version"],
    }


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
                "combat_behavior": monster.get("combat_behavior", ""),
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
    data.setdefault("combat_behavior", "")
    swarm_count = payload.swarm_count if monster else 1
    if swarm_count > 1:
        data["swarm_count"] = swarm_count
        data["swarm_members"] = [
            {
                "name": f"{payload.name} {index + 1}",
                "current_hp": payload.max_hp,
                "max_hp": payload.max_hp,
            }
            for index in range(swarm_count)
        ]
        data["current_hp"] = payload.max_hp * swarm_count
        data["max_hp"] = payload.max_hp * swarm_count
    legendary_budget = 3 if monster and monster.get("legendary_actions") else 0
    data["resource_max"] = {
        "action": swarm_count,
        "bonus_action": swarm_count,
        "reaction": swarm_count,
        "legendary_action": legendary_budget * swarm_count,
    }
    data["resources"] = data["resource_max"].copy()
    data["recharge_tokens"] = _initial_recharge_tokens(monster)
    data["recharge_rolls"] = {}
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
    updates = patch.model_dump(exclude_unset=True)
    if "name" in updates:
        if updates["name"] is None:
            updates.pop("name")
        else:
            updates["name"] = updates["name"].strip()
            if not updates["name"]:
                raise HTTPException(422, "Combatant name cannot be empty")
    participant.update(updates)
    if participant.get("swarm_members"):
        participant["max_hp"] = sum(
            member["max_hp"] for member in participant["swarm_members"]
        )
        participant["current_hp"] = sum(
            member["current_hp"] for member in participant["swarm_members"]
        )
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


@app.patch(
    "/api/encounters/{encounter_id}/participants/{participant_id}/swarm-members/{member_index}"
)
def update_swarm_member(
    encounter_id: str,
    participant_id: str,
    member_index: int,
    patch: SwarmMemberUpdate,
) -> dict[str, Any]:
    encounter = store.get_encounter(encounter_id)
    if encounter is None:
        raise HTTPException(404, "Encounter not found")
    participant = next(
        (p for p in encounter["participants"] if p["id"] == participant_id), None
    )
    if participant is None or not participant.get("swarm_members"):
        raise HTTPException(404, "Swarm not found")
    if not 0 <= member_index < len(participant["swarm_members"]):
        raise HTTPException(404, "Swarm member not found")
    member = participant["swarm_members"][member_index]
    member.update(patch.model_dump())
    member["current_hp"] = min(member["current_hp"], member["max_hp"])
    participant["max_hp"] = sum(m["max_hp"] for m in participant["swarm_members"])
    participant["current_hp"] = sum(
        m["current_hp"] for m in participant["swarm_members"]
    )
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


def _refresh_round_resources(encounter: dict[str, Any]) -> None:
    for participant in encounter["participants"]:
        participant["resources"] = participant["resource_max"].copy()
        monster = participant.get("monster")
        tokens = participant.setdefault("recharge_tokens", {})
        for key, available in _initial_recharge_tokens(monster).items():
            tokens.setdefault(key, available)
        participant["recharge_rolls"] = {}
        for collection in ("actions", "reactions", "legendary_actions"):
            for index, action in enumerate((monster or {}).get(collection, [])):
                recharge_on = action.get("recharge_on", [])
                key = f"{collection}:{index}"
                if recharge_on and not tokens.get(key, True):
                    roll = random.randint(1, 6)
                    recharged = roll in recharge_on
                    tokens[key] = recharged
                    participant["recharge_rolls"][key] = {
                        "roll": roll,
                        "ready": recharged,
                        "round": encounter["round"],
                    }


@app.post("/api/encounters/{encounter_id}/next-turn")
def next_turn(encounter_id: str) -> dict[str, Any]:
    encounter = store.get_encounter(encounter_id)
    if encounter is None:
        raise HTTPException(404, "Encounter not found")
    if encounter["participants"]:
        encounter["turn_index"] += 1
        if encounter["turn_index"] >= len(encounter["participants"]):
            encounter["turn_index"] = 0
            encounter["round"] += 1
            _refresh_round_resources(encounter)
        encounter.pop("active_participant", None)
    return store.save_encounter(encounter, encounter_id)


@app.post("/api/encounters/{encounter_id}/next-round")
def next_round(encounter_id: str) -> dict[str, Any]:
    encounter = store.get_encounter(encounter_id)
    if encounter is None:
        raise HTTPException(404, "Encounter not found")
    if encounter["participants"]:
        encounter["round"] += 1
        encounter["turn_index"] = 0
        encounter.pop("active_participant", None)
        _refresh_round_resources(encounter)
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
    swarm_members = participant.get("swarm_members") or []
    active_members = [member for member in swarm_members if member["current_hp"] > 0]
    if swarm_members and not active_members:
        raise HTTPException(409, "No living swarm members can take this action")
    use_count = (
        min(len(active_members), participant["resources"][resource] // cost)
        if swarm_members
        else 1
    )
    if use_count == 0:
        raise HTTPException(409, f"Not enough {resource.replace('_', ' ')} tokens")
    if swarm_members:
        active_members = active_members[:use_count]
    total_cost = cost * use_count
    if participant["resources"][resource] < total_cost:
        raise HTTPException(
            409,
            f"Not enough {resource.replace('_', ' ')} tokens for all living swarm members",
        )
    recharge_on = action.get("recharge_on", [])
    recharge_key = f"{payload.collection}:{payload.action_index}"
    recharge_tokens = participant.setdefault(
        "recharge_tokens", _initial_recharge_tokens(monster)
    )
    if recharge_on and not recharge_tokens.get(recharge_key, True):
        raise HTTPException(409, "This action is still recharging")

    def roll_attack(attack_action: dict[str, Any]) -> dict[str, Any]:
        attack = None
        critical = False
        hit = None
        if attack_action.get("attack_bonus") is not None:
            d20 = random.randint(1, 20)
            total = d20 + attack_action["attack_bonus"]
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
                "bonus": attack_action["attack_bonus"],
                "total": total,
                "target_ac": payload.target_ac,
                "target_name": payload.target_name,
                "hit": hit,
                "critical": critical,
            }

        damage_results = []
        if hit is not False:
            for damage in attack_action.get("damage", []):
                rolled = _roll_dice(damage["dice"], critical=critical)
                rolled["damage_type"] = damage.get("damage_type", "damage")
                damage_results.append(rolled)
        return {
            "action": attack_action["name"],
            "attack": attack,
            "damage": damage_results,
        }

    def roll_sequence() -> list[dict[str, Any]]:
        results = []
        if action.get("multiattack"):
            for step in action["multiattack"]:
                component = next(
                    (
                        candidate
                        for candidate in monster.get("actions", [])
                        if candidate["name"].casefold() == step["action"].casefold()
                    ),
                    None,
                )
                if component is None or component is action:
                    raise HTTPException(
                        422, f"Invalid Multiattack component: {step['action']}"
                    )
                if component.get("attack_bonus") is None and not component.get("damage"):
                    raise HTTPException(
                        422,
                        f"Multiattack component is not a rollable attack: {step['action']}",
                    )
                results.extend(
                    roll_attack(component) for _ in range(step["count"])
                )
        else:
            results.append(roll_attack(action))
        return results

    swarm_rolls = (
        [
            {"member": member["name"], "attacks": roll_sequence()}
            for member in active_members
        ]
        if swarm_members
        else None
    )
    attack_results = roll_sequence() if not swarm_members else []

    participant["resources"][resource] -= total_cost
    if recharge_on:
        recharge_tokens[recharge_key] = False
        participant.setdefault("recharge_rolls", {}).pop(recharge_key, None)
    updated = store.save_encounter(encounter, encounter_id)
    recharge_result = (
        {"available": False, "recharge_on": recharge_on} if recharge_on else None
    )
    if swarm_rolls is not None:
        return {
            "action": action["name"],
            "swarm_rolls": swarm_rolls,
            "resource": resource,
            "spent": total_cost,
            "recharge": recharge_result,
            "encounter": updated,
        }
    if action.get("multiattack"):
        return {
            "action": action["name"],
            "attacks": attack_results,
            "resource": resource,
            "spent": cost,
            "recharge": recharge_result,
            "encounter": updated,
        }
    result = attack_results[0]
    return {
        "action": action["name"],
        "attack": result["attack"],
        "damage": result["damage"],
        "resource": resource,
        "spent": cost,
        "recharge": recharge_result,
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
