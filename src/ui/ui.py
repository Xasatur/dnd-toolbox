"""Streamlit interface for running encounters and managing the compendium."""

from __future__ import annotations

import json
import base64
import html
import os
import csv
import io

import requests
import streamlit as st
from src.ui.battlevision import render_battlevision
from src.battlevision.detector import load_screenshot
from src.battlevision.models import GridCalibration
from src.battlevision.terrain import analyze_terrain, cells_crossed, segments_intersect, suggested_blocked_cells

API = os.getenv("TOOLBOX_API_URL", "http://127.0.0.1:8000")
st.set_page_config(page_title="DM Toolbox", page_icon="🐉", layout="wide")
st.markdown(
    """
    <style>
      .block-container { padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1500px; }
      h1, h2, h3 { letter-spacing: -0.035em; }
      h1 { font-weight: 750; }
      [data-testid="stCaptionContainer"] { color: #a9b5c5; }
      [data-testid="stMetric"] { background: #19232f; border: 1px solid #2b3949;
        padding: 1rem 1.1rem; border-radius: 14px; }
      [data-testid="stExpander"] { border: 1px solid #2b3949; border-radius: 13px; }
      .token-strip { display:flex; flex-wrap:wrap; gap:.55rem; margin:.25rem 0 .85rem; }
      .token-chip { display:flex; align-items:center; gap:.4rem; padding:.38rem .62rem;
        border:1px solid #344355; border-radius:999px; background:#151d27; }
      .token-chip.ready { border-color:#8b713c; background:#282317; }
      .token-glyph { font-size:1.08rem; line-height:1; }
      .token-glyph.ready { filter:drop-shadow(0 0 5px #e8bd68) drop-shadow(0 0 10px #b88632); }
      .token-glyph.spent { filter:grayscale(1); opacity:.3; }
      .token-count { color:#a9b5c5; font-size:.8rem; font-variant-numeric:tabular-nums; }
      .stButton > button, [data-testid="stFormSubmitButton"] > button {
        border-radius: 10px; font-weight: 650; min-height: 2.7rem;
      }
      [data-baseweb="tab-list"] { gap: .45rem; border-bottom: 1px solid #2b3949; }
      [data-baseweb="tab"] { padding: .75rem 1rem; }
      [data-baseweb="tab"][aria-selected="true"] { color: #e8bd68; }
      a.combatant-jump { display:block; padding:.35rem .1rem; color:#d8e0ea; text-decoration:none; }
      a.combatant-jump:hover { color:#e8bd68; }
      .roll-calculation { color:#a9b5c5; }
      .roll-total { display:inline-block; padding:.08rem .45rem; border-radius:6px;
        background:#e8bd68; color:#111820; font-size:1.12rem; font-weight:850; }
      .roll-damage-total { display:inline-block; padding:.08rem .4rem; border-radius:6px;
        background:#49301e; color:#ffd18a; font-size:1.05rem; font-weight:800; }
      .roll-hit { color:#62e2ad; font-weight:750; }
      .roll-miss { color:#ff8790; font-weight:750; }
      .roll-critical { color:#ffd36f; font-weight:850; }
    </style>
    """,
    unsafe_allow_html=True,
)


def api(method: str, path: str, **kwargs):
    try:
        response = requests.request(method, f"{API}{path}", timeout=20, **kwargs)
        if response.status_code >= 400:
            detail = response.json().get("detail", response.text)
            st.error(f"API: {detail}")
            return None
        return response.json() if response.content else {}
    except requests.RequestException:
        st.error("The local API is not responding. Start the app with `python run.py`.")
        return None


def _get_owlbear_blocked_cells(scene: dict) -> tuple[set[tuple[int, int]], str | None]:
    """Compute the image-derived obstruction hints once for a submitted map."""
    snapshot_id = scene.get("snapshot_id")
    cached = st.session_state.get("owlbear_blocker_cache")
    if cached and cached.get("snapshot_id") == snapshot_id:
        return cached["cells"], cached.get("error")
    try:
        payload = api("GET", "/api/battlevision/owlbear-scene/image") or {}
        image_bytes = base64.b64decode(payload["image_base64"], validate=True)
        image = load_screenshot(image_bytes, scene.get("image_name", "map.jpg"))
        grid = GridCalibration(
            cell_size_pixels=float(scene["image_grid_dpi"]),
            origin_x=float(scene["image_grid_offset_x"]),
            origin_y=float(scene["image_grid_offset_y"]),
            feet_per_cell=float(scene["feet_per_cell"]),
        )
        cells, _palette = analyze_terrain(image, grid, cluster_count=4)
        blocked, _threshold = suggested_blocked_cells(cells)
        result = {"snapshot_id": snapshot_id, "cells": blocked, "error": None}
    except Exception as error:
        result = {"snapshot_id": snapshot_id, "cells": set(), "error": str(error)}
    st.session_state["owlbear_blocker_cache"] = result
    return result["cells"], result["error"]


def _owlbear_line_status(
    attacker: dict, target: dict, scene: dict | None,
    blocked_cells: set[tuple[int, int]],
) -> tuple[str | None, list[tuple[int, int]]]:
    """Compare two named combatants against the latest Owlbear scene snapshot."""
    if not scene:
        return None, []
    by_participant = {
        token.get("participant_id"): token
        for token in scene.get("tokens", [])
        if token.get("participant_id")
    }
    by_name = {
        str(token.get("name", "")).strip().casefold(): token
        for token in scene.get("tokens", [])
    }
    first = by_participant.get(attacker.get("id")) or by_name.get(
        str(attacker.get("name", "")).strip().casefold()
    )
    second = by_participant.get(target.get("id")) or by_name.get(
        str(target.get("name", "")).strip().casefold()
    )
    if not first or not second:
        return None, []

    wall_hits = [
        wall for wall in scene.get("walls", [])
        if segments_intersect(
            (first["pixel_x"], first["pixel_y"]),
            (second["pixel_x"], second["pixel_y"]),
            (wall["x1"], wall["y1"]),
            (wall["x2"], wall["y2"]),
        )
    ]
    if wall_hits:
        return "blocked by Owlbear wall", []

    hits = cells_crossed(
        (int(first["grid_x"]), int(first["grid_y"])),
        (int(second["grid_x"]), int(second["grid_y"])),
        blocked_cells,
    )
    if hits:
        return "possible map obstruction", hits
    return "no obstruction detected", []


def _portrait_source(monster: dict) -> str | None:
    image_url = monster.get("image_url")
    if image_url and image_url.startswith("/"):
        return f"{API.rstrip('/')}{image_url}"
    return image_url


def _upload_portrait(monster_id: str, uploaded) -> bool:
    if uploaded.size > 8 * 1024 * 1024:
        st.error("Portraits must be 8 MB or smaller.")
        return False
    result = api(
        "PUT",
        f"/api/monsters/{monster_id}/image",
        data=uploaded.getvalue(),
        headers={"Content-Type": uploaded.type},
    )
    return result is not None


def refresh():
    st.rerun()


def _format_roll(result: dict) -> str:
    def format_attack(name: str, attack: dict | None, damage: list[dict]) -> str:
        part = f"{name}: "
        if attack:
            part += f"d20 {attack['d20']} + {attack['bonus']} = {attack['total']}"
            if attack.get("target_ac") is not None:
                outcome = (
                    "critical hit"
                    if attack["critical"]
                    else "hit" if attack["hit"] else "miss"
                )
                part += f" vs {attack.get('target_name') or 'target'} (AC {attack['target_ac']}) — {outcome}"
            elif attack["critical"]:
                part += " — critical hit"
            else:
                part += " — target AC not set"
        if damage:
            amounts = ", ".join(
                f"{entry['total']} {entry['damage_type']} ({entry['expression']}: "
                f"{', '.join(str(roll) for roll in entry['rolls'])}"
                f"{entry['modifier']:+d})"
                for entry in damage
            )
            part += f" · Damage: {amounts}"
        return part

    has_attack_output = (
        result.get("attacks") is not None
        or result.get("attack")
        or result.get("damage")
    )
    text = f"{result['action']}: " if has_attack_output else f"Used {result['action']}"
    if result.get("attacks") is not None:
        text += "; ".join(
            format_attack(item["action"], item.get("attack"), item.get("damage", []))
            for item in result["attacks"]
        )
    elif has_attack_output:
        text += format_attack(
            result["action"], result.get("attack"), result.get("damage", [])
        )
    text += f" · spent {result['spent']} {result['resource'].replace('_', ' ')} token"
    if result["spent"] != 1:
        text += "s"
    if result.get("recharge"):
        text += " · recharge action is now cooling down"
    return text


def _render_roll_result(result: dict) -> None:
    with st.container(border=True):
        st.markdown(f"**{html.escape(result['action'])}**")
        if result.get("swarm_rolls") is not None:
            attack_groups = []
            for member_roll in result["swarm_rolls"]:
                st.markdown(f"**{html.escape(member_roll['member'])}**")
                attack_groups.append(member_roll["attacks"])
        elif result.get("attacks") is not None:
            attack_groups = [result["attacks"]]
        else:
            attack_groups = [[{
                "action": result["action"],
                "attack": result.get("attack"),
                "damage": result.get("damage", []),
            }]]
        for attacks in attack_groups:
            for item in attacks:
                attack = item.get("attack")
                damage_results = item.get("damage", [])
                if item.get("action") != result["action"]:
                    st.markdown(f"**{html.escape(item['action'])}**")
                if attack:
                    calculation = f"d20 {attack['d20']} {attack['bonus']:+d}"
                    if attack.get("target_ac") is None:
                        outcome = "target AC not set"
                        outcome_class = "roll-calculation"
                    elif attack["critical"]:
                        outcome = "critical hit"
                        outcome_class = "roll-critical"
                    elif attack["hit"]:
                        outcome = "hit"
                        outcome_class = "roll-hit"
                    else:
                        outcome = "miss"
                        outcome_class = "roll-miss"
                    target = ""
                    if attack.get("target_ac") is not None:
                        target = (
                            f" vs {html.escape(attack.get('target_name') or 'target')}"
                            f" (AC {attack['target_ac']})"
                        )
                    st.markdown(
                        f'<p><span class="roll-calculation">{calculation}</span> = '
                        f'<span class="roll-total">{attack["total"]}</span>{target} '
                        f'<span class="{outcome_class}">{outcome.upper()}</span></p>',
                        unsafe_allow_html=True,
                    )
                for damage in damage_results:
                    rolls = ", ".join(str(value) for value in damage["rolls"])
                    calculation = (
                        f"{html.escape(damage['expression'])} · rolls {rolls}"
                        f" {damage['modifier']:+d}"
                    )
                    st.markdown(
                        f'<p><span class="roll-calculation">'
                        f"{html.escape(damage['damage_type'])}: {calculation}</span> = "
                        f'<span class="roll-damage-total">{damage["total"]}</span></p>',
                        unsafe_allow_html=True,
                    )
                if not attack and not damage_results:
                    st.caption("Action used.")
        spent = result["spent"]
        resource = result["resource"].replace("_", " ")
        token_label = f"{resource} token" if spent == 1 else f"{resource} tokens"
        st.caption(f"Spent {spent} {token_label}.")
        if result.get("recharge"):
            st.caption("Recharge action is now cooling down.")


def _token_markup(label: str, icon: str, current: int, maximum: int) -> str:
    tokens = "".join(
        f'<span class="token-glyph {"ready" if index < current else "spent"}" '
        f'title="{label} {"ready" if index < current else "spent"}">{icon}</span>'
        for index in range(maximum)
    )
    if not tokens:
        tokens = '<span class="token-glyph spent">·</span>'
    return (
        f'<div class="token-chip {"ready" if current else "spent"}" '
        f'aria-label="{label}: {current} of {maximum} remaining">'
        f"<span>{tokens}</span><span>{label}</span>"
        f'<span class="token-count">{current}/{maximum}</span></div>'
    )


st.title("🐉 DM Toolbox")
st.caption(
    "A local-first workspace for encounters, creature references, spells, and loot."
)

encounter_tab, battlevision_tab, add_tab, compendium_tab, spells_tab, loot_tab = (
    st.tabs(
        [
            "⚔️ Encounters",
            "🔭 BattleVision",
            "➕ Add monsters",
            "📚 Compendium",
            "✨ Spellbook",
            "🎁 Loot",
        ]
    )
)

with add_tab:
    st.subheader("Bring creatures into your game")
    st.caption(
        "Import open SRD creatures, build a homebrew stat block, or import complete stat blocks from JSON."
    )

    with st.container(border=True):
        st.markdown("### Open 2014 SRD")
        st.write(
            "Quick import a popular creature, or search the SRD library. Imported stat blocks include source and license attribution."
        )
        popular = [
            ("Goblin", "goblin"),
            ("Orc", "orc"),
            ("Wolf", "wolf"),
            ("Skeleton", "skeleton"),
        ]
        for row_start in range(0, len(popular), 4):
            columns = st.columns(4)
            for column, (name, slug) in zip(
                columns, popular[row_start : row_start + 4]
            ):
                if column.button(
                    f"＋ {name}", key=f"quick-srd-{slug}", use_container_width=True
                ):
                    imported = api("POST", f"/api/sources/srd/monsters/{slug}")
                    if imported:
                        st.toast(f"{imported['name']} added to your compendium")
                        refresh()

        with st.form("srd-search"):
            search_col, button_col = st.columns([4, 1])
            srd_query = search_col.text_input(
                "Search SRD creatures", placeholder="e.g. adult black dragon"
            )
            search = button_col.form_submit_button(
                "Search", type="primary", use_container_width=True
            )
        if search and srd_query.strip():
            result = api(
                "GET", "/api/sources/srd/monsters", params={"q": srd_query.strip()}
            )
            st.session_state["srd_results"] = (result or {}).get("results", [])
        srd_results = st.session_state.get("srd_results", [])
        if search and not srd_results:
            st.info("No matches found. Try another name.")
        if srd_results:
            srd_options = {
                f"{item['name']} ({item['index']})": item["index"]
                for item in srd_results
            }
            with st.form("srd-import"):
                result_col, import_col = st.columns([4, 1])
                slug = srd_options[
                    result_col.selectbox("Choose a creature", list(srd_options))
                ]
                import_creature = import_col.form_submit_button(
                    "Import", type="primary", use_container_width=True
                )
            if import_creature:
                imported = api("POST", f"/api/sources/srd/monsters/{slug}")
                if imported:
                    st.session_state["srd_results"] = []
                    st.toast(f"{imported['name']} added to your compendium")
                    refresh()

    with st.expander("Create a homebrew stat block"):
        st.write(
            "Build a basic stat block with one trait and one action. Use JSON import for multiple actions or more complex features."
        )
        with st.form("create-homebrew-creature", clear_on_submit=True):
            name_col, icon_col = st.columns([4, 1])
            homebrew_name = name_col.text_input("Creature name", max_chars=160)
            homebrew_icon = icon_col.text_input("Icon", value="🐉", max_chars=12)
            size_col, type_col, alignment_col = st.columns(3)
            size = size_col.selectbox(
                "Size",
                ["Tiny", "Small", "Medium", "Large", "Huge", "Gargantuan", "Unknown"],
                index=2,
            )
            creature_type = type_col.text_input("Creature type", value="Unknown")
            alignment = alignment_col.text_input("Alignment", value="Unaligned")
            ac_col, hp_col, speed_col, cr_col = st.columns(4)
            armor_class = ac_col.number_input("Armor class", 0, 50, 10)
            hit_points = hp_col.number_input("Hit points", 1, 100000, 10)
            speed = speed_col.text_input("Speed", value="30 ft.")
            challenge_rating = cr_col.text_input("Challenge rating", value="Unknown")
            st.markdown("**Ability scores**")
            ability_cols = st.columns(6)
            abilities = {
                key: col.number_input(label, 1, 40, 10, key=f"homebrew-{key}")
                for col, (key, label) in zip(
                    ability_cols,
                    [
                        ("str", "STR"),
                        ("dex", "DEX"),
                        ("con", "CON"),
                        ("int", "INT"),
                        ("wis", "WIS"),
                        ("cha", "CHA"),
                    ],
                )
            }
            st.markdown("**Optional trait**")
            trait_name = st.text_input("Trait name")
            trait_description = st.text_area("Trait description", height=70)
            st.markdown("**Action**")
            action_name = st.text_input("Action name", value="Strike")
            action_kind_label = st.selectbox(
                "Action type",
                ["Action", "Bonus action", "Reaction", "Legendary action"],
            )
            action_description = st.text_area("Action description", height=90)
            recharge_on = st.multiselect(
                "Recharge on d6 (leave empty if not rechargeable)",
                options=[1, 2, 3, 4, 5, 6],
                default=[],
            )
            is_attack = st.checkbox("This action uses an attack roll", value=True)
            attack_col, damage_col, damage_type_col = st.columns(3)
            attack_bonus = attack_col.number_input("Attack bonus", -20, 40, 0)
            damage_dice = damage_col.text_input("Damage dice", placeholder="1d6+3")
            damage_type = damage_type_col.text_input("Damage type", value="slashing")
            legendary_cost = st.number_input(
                "Legendary action cost (used only for legendary actions)", 1, 3, 1
            )
            source = st.text_input("Source", value="Homebrew", max_chars=160)
            license_name = st.text_input(
                "License / attribution", value="Original homebrew", max_chars=240
            )
            attribution = st.text_input("Attribution (optional)", max_chars=2000)
            combat_behavior = st.text_area(
                "Combat Behaviour (optional)",
                height=100,
                placeholder="How the creature chooses targets and uses its abilities.",
            )
            homebrew_portrait = st.file_uploader(
                "Monster portrait (optional)",
                type=["png", "jpg", "jpeg", "webp"],
                key="homebrew-portrait",
            )
            create_homebrew = st.form_submit_button(
                "Save to compendium", type="primary"
            )

        if create_homebrew:
            if not homebrew_name.strip() or not action_name.strip():
                st.error("Enter both a creature name and an action name.")
            else:
                normalized_kind = {
                    "Action": "action",
                    "Bonus action": "bonus_action",
                    "Reaction": "reaction",
                    "Legendary action": "legendary_action",
                }[action_kind_label]
                action = {
                    "name": action_name.strip(),
                    "description": action_description,
                    "kind": normalized_kind,
                    "cost": int(legendary_cost),
                    "damage": (
                        [
                            {
                                "dice": damage_dice.strip(),
                                "damage_type": damage_type.strip() or "damage",
                            }
                        ]
                        if damage_dice.strip()
                        else []
                    ),
                    "recharge_on": recharge_on,
                }
                if is_attack:
                    action["attack_bonus"] = int(attack_bonus)
                collection = {
                    "action": "actions",
                    "bonus_action": "actions",
                    "reaction": "reactions",
                    "legendary_action": "legendary_actions",
                }[normalized_kind]
                creature = {
                    "name": homebrew_name.strip(),
                    "size": size,
                    "creature_type": creature_type.strip() or "Unknown",
                    "alignment": alignment.strip() or "Unaligned",
                    "armor_class": int(armor_class),
                    "hit_points": int(hit_points),
                    "speed": speed.strip() or "30 ft.",
                    "challenge_rating": challenge_rating.strip() or "Unknown",
                    "icon": homebrew_icon.strip() or "🐉",
                    "abilities": {key: int(value) for key, value in abilities.items()},
                    "traits": (
                        [
                            {
                                "name": trait_name.strip(),
                                "description": trait_description,
                                "kind": "trait",
                            }
                        ]
                        if trait_name.strip()
                        else []
                    ),
                    "actions": [],
                    "reactions": [],
                    "legendary_actions": [],
                    "attribution": attribution.strip(),
                    "combat_behavior": combat_behavior.strip(),
                }
                creature[collection].append(action)
                result = api(
                    "POST",
                    "/api/monsters/import",
                    json={
                        "source": source.strip() or "Homebrew",
                        "license": license_name.strip() or "Original homebrew",
                        "monsters": [creature],
                    },
                )
                if result:
                    if homebrew_portrait:
                        _upload_portrait(result["monsters"][0]["id"], homebrew_portrait)
                    st.toast(f"{homebrew_name.strip()} added to your compendium")
                    refresh()

    with st.expander("Import stat blocks from JSON"):
        st.write(
            "Import one or more complete creature stat blocks. Multiattack actions can list their component attacks and counts; the whole sequence then uses one Action token. Add `recharge_on: [5, 6]` to a rechargeable action for recharge checks at each new round. Only import content you created, have permission to use, or that is explicitly available under its stated license."
        )
        uploaded = st.file_uploader("Choose a .json bundle", type=["json"])
        if uploaded and st.button("Validate and import bundle", type="primary"):
            try:
                bundle = json.loads(uploaded.getvalue())
                result = api("POST", "/api/monsters/import", json=bundle)
                if result:
                    st.success(f"Imported {result['imported']} creature(s).")
                    refresh()
            except (json.JSONDecodeError, UnicodeDecodeError):
                st.error("That file is not valid UTF-8 JSON.")

    with st.expander("Show the stat block JSON format"):
        st.code(
            json.dumps(
                {
                    "source": "Your source title",
                    "license": "Your license or permission reference",
                    "monsters": [
                        {
                            "name": "Example creature",
                            "size": "Medium",
                            "creature_type": "Beast",
                            "alignment": "Unaligned",
                            "armor_class": 13,
                            "hit_points": 22,
                            "speed": "30 ft.",
                            "challenge_rating": "1",
                            "icon": "🐺",
                            "combat_behavior": "Describe its tactics and priorities.",
                            "abilities": {
                                "str": 14,
                                "dex": 15,
                                "con": 12,
                                "int": 3,
                                "wis": 12,
                                "cha": 6,
                            },
                            "traits": [],
                            "reactions": [],
                            "actions": [
                                {
                                    "name": "Multiattack",
                                    "description": "The creature makes two Bite attacks.",
                                    "kind": "action",
                                    "multiattack": [{"action": "Bite", "count": 2}],
                                },
                                {
                                    "name": "Bite",
                                    "description": "Describe the action.",
                                    "kind": "action",
                                    "attack_bonus": 5,
                                    "damage": [
                                        {"dice": "1d6+3", "damage_type": "piercing"}
                                    ],
                                },
                            ],
                            "legendary_actions": [],
                        }
                    ],
                },
                indent=2,
                ensure_ascii=False,
            ),
            language="json",
        )

with encounter_tab:
    encounters = (api("GET", "/api/encounters") or {}).get("encounters", [])
    monsters = (api("GET", "/api/monsters") or {}).get("monsters", [])
    owl_scene = (api("GET", "/api/battlevision/owlbear-scene") or {}).get("scene")
    owl_blocked_cells: set[tuple[int, int]] = set()
    owl_terrain_error = None
    if owl_scene:
        with st.spinner("Analyzing map obstacles for the Encounter Helper…"):
            owl_blocked_cells, owl_terrain_error = _get_owlbear_blocked_cells(owl_scene)
        if owl_terrain_error:
            st.info(f"Owlbear visibility hints unavailable: {owl_terrain_error}")
    left, main = st.columns([1, 2.3], gap="large")
    with left:
        st.subheader("Your encounters")
        if owl_scene and st.button(
            "Refresh Owlbear positions", key="encounter-refresh-owlbear"
        ):
            st.rerun()
        if encounters:
            encounter_labels = {
                f"{item['name']} · Round {item['round']}": item["id"]
                for item in encounters
            }
            labels = list(encounter_labels)
            saved_id = st.session_state.get("selected_encounter")
            default_index = next(
                (
                    index
                    for index, label in enumerate(labels)
                    if encounter_labels[label] == saved_id
                ),
                0,
            )
            selected_label = st.selectbox(
                "Select encounter", labels, index=default_index
            )
            encounter_id = encounter_labels[selected_label]
            st.session_state["selected_encounter"] = encounter_id
        else:
            encounter_id = None
            st.info(
                "Create an encounter to start tracking initiative and combat state."
            )
        with st.form("create_encounter", clear_on_submit=True):
            encounter_name = st.text_input(
                "New encounter name", placeholder="The Sunken Temple"
            )
            create = st.form_submit_button("Create encounter", type="primary")
        if create and encounter_name.strip():
            result = api(
                "POST", "/api/encounters", json={"name": encounter_name.strip()}
            )
            if result:
                st.session_state["selected_encounter"] = result["id"]
                refresh()

        if encounter_id:
            options = {"Player character / custom": None}
            options.update(
                {
                    f"{m['icon']} {m['name']} · {m['challenge_rating']} CR": m
                    for m in monsters
                }
            )
            selected = st.selectbox("Add a creature", list(options))
            template = options[selected]
            with st.form("add_participant", clear_on_submit=True):
                participant_name = st.text_input(
                    "Name", value=template["name"] if template else ""
                )
                a, b, c = st.columns(3)
                initiative = a.number_input(
                    "Initiative", min_value=-100, max_value=100, value=0
                )
                max_hp = b.number_input(
                    "Hit points",
                    min_value=1,
                    max_value=100000,
                    value=template["hit_points"] if template else 10,
                )
                armor_class = c.number_input(
                    "Armor Class",
                    min_value=0,
                    max_value=50,
                    value=template["armor_class"] if template else 10,
                )
                swarm_count = st.number_input(
                    "Swarm count",
                    min_value=1,
                    max_value=50,
                    value=1,
                    help="Add identical creatures as one initiative entry with individual HP tabs.",
                )
                add = st.form_submit_button("Add to initiative", type="primary")
            if add:
                if not participant_name.strip():
                    st.warning("Enter a name for this combatant.")
                elif not template and swarm_count > 1:
                    st.warning("Swarm mode requires a creature from the compendium.")
                else:
                    api(
                        "POST",
                        f"/api/encounters/{encounter_id}/participants",
                        json={
                            "monster_id": template["id"] if template else None,
                            "name": participant_name.strip(),
                            "initiative": initiative,
                            "max_hp": max_hp,
                            "armor_class": armor_class,
                            "swarm_count": int(swarm_count) if template else 1,
                        },
                    )
                    refresh()

            with st.expander("Add a whole player party"):
                st.caption(
                    "Paste one character per line as: Name, AC, HP, Initiative. "
                    "Initiative can be 0 for now. A header row is optional."
                )
                with st.form("bulk_add_players", clear_on_submit=True):
                    party_text = st.text_area(
                        "Player characters",
                        placeholder="Aria, 16, 38, 14\nBram, 18, 45, 9",
                        height=110,
                    )
                    add_party = st.form_submit_button("Add players")
                if add_party:
                    imported = []
                    try:
                        for row in csv.reader(io.StringIO(party_text)):
                            if not row or not any(cell.strip() for cell in row):
                                continue
                            if row[0].strip().casefold() in {"name", "character"}:
                                continue
                            if len(row) != 4:
                                raise ValueError(
                                    "Each row needs four values: Name, AC, HP, Initiative."
                                )
                            player_name = row[0].strip()
                            player_ac, player_hp, player_init = map(
                                int, (cell.strip() for cell in row[1:])
                            )
                            if not player_name or not 0 <= player_ac <= 50:
                                raise ValueError("Check the player name and AC (0–50).")
                            if not 1 <= player_hp <= 100000 or not -100 <= player_init <= 100:
                                raise ValueError(
                                    "HP must be 1–100000 and initiative -100–100."
                                )
                            imported.append(
                                {
                                    "name": player_name,
                                    "armor_class": player_ac,
                                    "max_hp": player_hp,
                                    "initiative": player_init,
                                }
                            )
                    except (ValueError, csv.Error) as error:
                        st.error(f"Could not import party: {error}")
                    else:
                        if not imported:
                            st.warning("Paste at least one player character row.")
                        else:
                            for player in imported:
                                api(
                                    "POST",
                                    f"/api/encounters/{encounter_id}/participants",
                                    json=player,
                                )
                            st.success(f"Added {len(imported)} player characters.")
                            refresh()

    with main:
        if encounter_id:
            encounter = api("GET", f"/api/encounters/{encounter_id}")
            if encounter:
                participants = sorted(
                    encounter["participants"],
                    key=lambda item: (-item["initiative"], item["name"].casefold()),
                )
                encounter["participants"] = participants
                active = encounter["active_participant"]
                focus_key = f"combat-focus-{encounter_id}"
                focus_mode = st.toggle(
                    "Combat focus mode", value=True, key=f"focus-mode-{encounter_id}",
                    help="Show one combatant at a time and keep the initiative list compact.",
                )
                labels = {
                    item["id"]: f"{'▶ ' if item['id'] == active else ''}{item['name']} · Init {item['initiative']}"
                    for item in participants
                }
                if active and focus_key not in st.session_state:
                    st.session_state[focus_key] = active
                if st.session_state.get(focus_key) not in labels and participants:
                    st.session_state[focus_key] = active or participants[0]["id"]
                with st.sidebar:
                    st.markdown(f"### {html.escape(encounter['name'])}")
                    st.caption("Initiative · highest first")
                    if participants:
                        st.radio(
                            "Choose combatant", [item["id"] for item in participants],
                            format_func=lambda participant_id: labels[participant_id],
                            key=focus_key, label_visibility="collapsed",
                        )
                header, controls = st.columns([2, 1])
                header.subheader(encounter["name"])
                header.caption(f"Round {encounter['round']} · Initiative order")
                st.caption(
                    "Each click starts the next round, refreshes action tokens, and returns to the top of initiative."
                )
                if controls.button(
                    "Next round →",
                    type="primary",
                    use_container_width=True,
                    disabled=not encounter["participants"],
                ):
                    round_result = api("POST", f"/api/encounters/{encounter_id}/next-round")
                    if round_result and round_result.get("active_participant"):
                        st.session_state[focus_key] = round_result["active_participant"]
                    refresh()

                if participants:
                    st.markdown("#### Quick HP & deaths")
                    quick_target_col, quick_amount_col, quick_buttons_col = st.columns([3, 1, 3])
                    quick_id = quick_target_col.selectbox(
                        "Combatant", [item["id"] for item in participants],
                        format_func=lambda participant_id: next(item["name"] for item in participants if item["id"] == participant_id),
                        index=next((i for i, item in enumerate(participants) if item["id"] == st.session_state.get(focus_key)), 0),
                        key=f"quick-target-{encounter_id}",
                    )
                    quick_participant = next(item for item in participants if item["id"] == quick_id)
                    quick_members = quick_participant.get("swarm_members", [])
                    member_index = None
                    if quick_members:
                        member_index = quick_target_col.selectbox(
                            "Creature", range(len(quick_members)),
                            format_func=lambda index: f"{quick_members[index]['name']} · {quick_members[index]['current_hp']}/{quick_members[index]['max_hp']} HP",
                            key=f"quick-member-{encounter_id}",
                        )
                        quick_hp = quick_members[member_index]["current_hp"]
                    else:
                        quick_hp = quick_participant["current_hp"]
                    quick_delta = quick_amount_col.number_input("HP change", min_value=1, max_value=100000, value=5, key=f"quick-delta-{encounter_id}")
                    if quick_members:
                        current_max = quick_members[member_index]["max_hp"]
                        quick_path = f"/api/encounters/{encounter_id}/participants/{quick_id}/swarm-members/{member_index}"
                        quick_patch = lambda value: api("PATCH", quick_path, json={"current_hp": max(0, min(current_max, value)), "max_hp": current_max})
                    else:
                        quick_path = f"/api/encounters/{encounter_id}/participants/{quick_id}"
                        quick_patch = lambda value: api("PATCH", quick_path, json={"current_hp": max(0, min(quick_participant['max_hp'], value))})
                    if quick_buttons_col.button("− Damage", key=f"quick-dmg-{encounter_id}"):
                        quick_patch(quick_hp - int(quick_delta)); refresh()
                    if quick_buttons_col.button("+ Heal", key=f"quick-heal-{encounter_id}"):
                        quick_patch(quick_hp + int(quick_delta)); refresh()
                    dead = quick_hp <= 0
                    if quick_buttons_col.button("Revive" if dead else "Mark dead", key=f"quick-death-{encounter_id}"):
                        quick_patch(1 if dead else 0); refresh()

                if not encounter["participants"]:
                    st.info(
                        "Add combatants from the compendium or create a player character."
                    )
                visible_participants = (
                    [item for item in participants if item["id"] == st.session_state.get(focus_key)]
                    if focus_mode else participants
                )
                for participant in visible_participants:
                    current = participant["id"] == active
                    title = f"{'▶ ' if current else ''}{participant['name']}"
                    creature = participant.get("monster")
                    swarm_members = participant.get("swarm_members", [])
                    living_swarm_members = [
                        member
                        for member in swarm_members
                        if member["current_hp"] > 0
                    ]
                    if swarm_members:
                        title += f" · Swarm of {len(swarm_members)}"
                    st.markdown(
                        f'<div id="combatant-{html.escape(participant["id"])}"></div>',
                        unsafe_allow_html=True,
                    )
                    with st.container(border=True):
                        portrait_col, top, remove_col = st.columns([0.7, 5, 1])
                        portrait = _portrait_source(creature or {})
                        if portrait:
                            portrait_col.image(portrait, width=72)
                        elif creature:
                            portrait_col.markdown(f"### {creature.get('icon', '🐉')}")
                        top.markdown(f"### {title}")
                        status = [f"Initiative {participant['initiative']}"]
                        if swarm_members:
                            status.insert(
                                0,
                                f"{len(living_swarm_members)}/{len(swarm_members)} alive · "
                                f"HP {participant['current_hp']}/{participant['max_hp']} total",
                            )
                        else:
                            status.insert(
                                0,
                                f"HP {participant['current_hp']}/{participant['max_hp']}",
                            )
                        if participant.get("armor_class") is not None:
                            status.append(f"AC {participant['armor_class']}")
                        if participant.get("map_position"):
                            position = participant["map_position"]
                            status.append(f"Map ({position['x']:g}, {position['y']:g})")
                        if participant.get("conditions"):
                            status.extend(participant["conditions"])
                        top.caption(" · ".join(status))
                        behavior_reminder = participant.get(
                            "combat_behavior", (creature or {}).get("combat_behavior", "")
                        )
                        if focus_mode and behavior_reminder:
                            st.info(f"**Plan:** {behavior_reminder}")
                        aura_benefits = [
                            (source, trait)
                            for source in participants
                            if participant["id"] in source.get("aura_recipients", [])
                            for trait in (source.get("monster") or {}).get("traits", [])
                            if "aura" in (
                                trait.get("name", "") + " " + trait.get("description", "")
                            ).casefold()
                        ]
                        for source, trait in aura_benefits:
                            st.warning(
                                f"**Aura reminder · {source['name']} — {trait['name']}**\n\n"
                                f"{trait.get('description', '')}"
                            )
                        if remove_col.button(
                            "Remove", key=f"remove-{participant['id']}"
                        ):
                            api(
                                "DELETE",
                                f"/api/encounters/{encounter_id}/participants/{participant['id']}",
                            )
                            refresh()
                        resources = participant.get("resources", {})
                        resource_max = participant.get("resource_max", {})
                        recharge_tokens = participant.get("recharge_tokens", {})
                        recharge_rolls = participant.get("recharge_rolls", {})
                        resource_labels = [
                            ("action", "Action", "⚔️"),
                            ("bonus_action", "Bonus", "✨"),
                            ("reaction", "Reaction", "🛡️"),
                            ("legendary_action", "Legendary", "👑"),
                        ]
                        resource_cols = st.columns(4)
                        for col, (resource, label, icon) in zip(
                            resource_cols, resource_labels
                        ):
                            available = resources.get(resource, 0)
                            maximum = resource_max.get(resource, 0)
                            col.markdown(
                                _token_markup(label, icon, available, maximum),
                                unsafe_allow_html=True,
                            )
                            if col.button(
                                "Spend",
                                key=f"spend-{participant['id']}-{resource}",
                                disabled=available < 1,
                                help=f"Spend one {label.lower()} token",
                            ):
                                api(
                                    "POST",
                                    f"/api/encounters/{encounter_id}/participants/{participant['id']}/resources/{resource}",
                                )
                                refresh()
                        with st.expander("Edit name, stats, notes & behaviour"):
                            with st.form(f"participant-{participant['id']}"):
                                name = st.text_input(
                                    "Name",
                                    value=participant["name"],
                                    max_chars=120,
                                    key=f"name-{participant['id']}",
                                )
                                if swarm_members:
                                    st.caption(
                                        "Edit each creature’s HP in its tab below."
                                    )
                                    ac_col, initiative_col = st.columns(2)
                                else:
                                    current_hp_col, max_hp_col, ac_col, initiative_col = (
                                        st.columns(4)
                                    )
                                    hp = current_hp_col.number_input(
                                        "Current HP",
                                        0,
                                        100000,
                                        participant["current_hp"],
                                        key=f"hp-{participant['id']}",
                                    )
                                    max_hp = max_hp_col.number_input(
                                        "Maximum HP",
                                        1,
                                        100000,
                                        participant["max_hp"],
                                        key=f"max-hp-{participant['id']}",
                                    )
                                armor_class = ac_col.number_input(
                                    "Armor Class",
                                    0,
                                    50,
                                    (
                                        participant["armor_class"]
                                        if participant.get("armor_class") is not None
                                        else 10
                                    ),
                                    key=f"ac-{participant['id']}",
                                )
                                init = initiative_col.number_input(
                                    "Initiative",
                                    -100,
                                    100,
                                    participant["initiative"],
                                    key=f"init-{participant['id']}",
                                )
                                conditions = st.text_input(
                                    "Conditions",
                                    value=", ".join(participant.get("conditions", [])),
                                    key=f"conditions-{participant['id']}",
                                    placeholder="Concentrating, prone",
                                )
                                notes = st.text_area(
                                    "Notes",
                                    value=participant.get("notes", ""),
                                    key=f"notes-{participant['id']}",
                                    height=70,
                                )
                                combat_behavior = st.text_area(
                                    "Combat Behaviour",
                                    value=participant.get(
                                        "combat_behavior",
                                        (creature or {}).get("combat_behavior", ""),
                                    ),
                                    key=f"combat-behavior-{participant['id']}",
                                    height=100,
                                    placeholder="How does this creature choose targets and use its abilities?",
                                )
                                save = st.form_submit_button("Save combatant")
                            if save:
                                api(
                                    "PATCH",
                                    f"/api/encounters/{encounter_id}/participants/{participant['id']}",
                                    json={
                                        "name": name,
                                        "armor_class": armor_class,
                                        "initiative": init,
                                        "conditions": [
                                            value.strip()
                                            for value in conditions.split(",")
                                            if value.strip()
                                        ],
                                        "notes": notes,
                                        "combat_behavior": combat_behavior,
                                        **({} if swarm_members else {"current_hp": hp, "max_hp": max_hp}),
                                    },
                                )
                                refresh()
                        if swarm_members:
                            member_tabs = st.tabs(
                                [member["name"] for member in swarm_members]
                            )
                            for index, (member_tab, member) in enumerate(
                                zip(member_tabs, swarm_members)
                            ):
                                with member_tab:
                                    with st.form(
                                        f"swarm-member-{participant['id']}-{index}"
                                    ):
                                        member_current_hp, member_max_hp = st.columns(2)
                                        new_member_hp = member_current_hp.number_input(
                                            "Current HP",
                                            0,
                                            100000,
                                            member["current_hp"],
                                            key=f"swarm-hp-{participant['id']}-{index}",
                                        )
                                        new_member_max_hp = member_max_hp.number_input(
                                            "Maximum HP",
                                            1,
                                            100000,
                                            member["max_hp"],
                                            key=f"swarm-max-hp-{participant['id']}-{index}",
                                        )
                                        save_member_hp = st.form_submit_button("Save HP")
                                    if save_member_hp:
                                        api(
                                            "PATCH",
                                            f"/api/encounters/{encounter_id}/participants/{participant['id']}/swarm-members/{index}",
                                            json={
                                                "current_hp": new_member_hp,
                                                "max_hp": new_member_max_hp,
                                            },
                                        )
                                        refresh()
                        if creature:
                            aura_traits = [
                                trait for trait in creature.get("traits", [])
                                if "aura" in (trait.get("name", "") + " " + trait.get("description", "")).casefold()
                            ]
                            if aura_traits:
                                with st.expander("Aura beneficiaries", expanded=bool(participant.get("aura_recipients"))):
                                    other_ids = [item["id"] for item in participants if item["id"] != participant["id"]]
                                    selected_aura = st.multiselect(
                                        "Creatures currently benefiting from this aura",
                                        other_ids,
                                        default=[value for value in participant.get("aura_recipients", []) if value in other_ids],
                                        format_func=lambda value: next(item["name"] for item in participants if item["id"] == value),
                                        key=f"aura-recipients-{participant['id']}",
                                    )
                                    if st.button("Save aura beneficiaries", key=f"save-aura-{participant['id']}"):
                                        api("PATCH", f"/api/encounters/{encounter_id}/participants/{participant['id']}", json={"aura_recipients": selected_aura})
                                        refresh()
                            with st.expander("Stat block details"):
                                if creature.get("description"):
                                    st.write(creature["description"])
                                st.caption(
                                    f"{creature['size']} {creature['creature_type']} · "
                                    f"{creature['alignment']} · {creature['speed']} · "
                                    f"Challenge {creature['challenge_rating']}"
                                )
                                if creature.get("abilities"):
                                    st.write(
                                        " · ".join(
                                            f"{key.upper()} {value}"
                                            for key, value in creature["abilities"].items()
                                        )
                                    )
                                for label, key in (
                                    ("Saving Throws", "saving_throws"),
                                    ("Skills", "skills"),
                                    ("Condition Immunities", "condition_immunities"),
                                    ("Senses", "senses"),
                                    ("Languages", "languages"),
                                ):
                                    if creature.get(key):
                                        st.write(f"**{label}:** {creature[key]}")
                            behavior = participant.get(
                                "combat_behavior",
                                creature.get("combat_behavior", ""),
                            )
                            if behavior:
                                with st.expander("Combat Behaviour"):
                                    st.write(behavior)
                            if creature.get("traits"):
                                with st.expander("Traits"):
                                    for trait in creature["traits"]:
                                        st.markdown(f"**{trait['name']}**")
                                        st.write(
                                            trait.get("description")
                                            or "No description provided."
                                        )
                            targets = [
                                item
                                for item in encounter["participants"]
                                if item["id"] != participant["id"]
                            ]
                            target = None
                            attack_actions = [
                                action
                                for action in creature.get("actions", [])
                                + creature.get("legendary_actions", [])
                                + creature.get("reactions", [])
                                if action.get("attack_bonus") is not None
                                or action.get("damage")
                                or action.get("multiattack")
                            ]
                            if attack_actions and targets:
                                target_labels = {}
                                target_visibility = {}
                                for item in targets:
                                    los_status, obstruction_cells = _owlbear_line_status(
                                        participant,
                                        item,
                                        owl_scene,
                                        owl_blocked_cells,
                                    )
                                    marker = (
                                        " · ⚠ possible obstruction"
                                        if los_status in {
                                            "blocked by Owlbear wall",
                                            "possible map obstruction",
                                        }
                                        else ""
                                    )
                                    label = (
                                        f"{item['name']} · AC "
                                        f"{item['armor_class'] if item.get('armor_class') is not None else 'not set'}"
                                        f"{marker} · {item['id'][:4]}"
                                    )
                                    target_labels[label] = item
                                    target_visibility[item["id"]] = (
                                        los_status,
                                        obstruction_cells,
                                    )
                                target_label = st.selectbox(
                                    "Attack target",
                                    list(target_labels),
                                    key=f"target-{participant['id']}",
                                )
                                target = target_labels[target_label]
                                los_status, obstruction_cells = target_visibility.get(
                                    target["id"], (None, [])
                                )
                                if los_status == "blocked by Owlbear wall":
                                    st.warning(
                                        "Owlbear wall geometry crosses this attack line. "
                                        "Check cover and the attack's rules before rolling."
                                    )
                                elif los_status == "possible map obstruction":
                                    cell_text = ", ".join(
                                        f"({x}, {y})" for x, y in obstruction_cells
                                    )
                                    st.warning(
                                        "The map image has a likely obstacle along this line"
                                        + (f" at grid cell(s) {cell_text}" if cell_text else "")
                                        + ". Confirm the barricade/house visually before rolling."
                                    )
                                elif los_status == "no obstruction detected":
                                    st.caption(
                                        "No likely obstruction found on the current map line; "
                                        "this does not evaluate cover or the Hidden condition."
                                    )
                                elif owl_scene:
                                    st.caption(
                                        "No matching Owlbear token name; line of sight was not checked."
                                    )
                                if target.get("armor_class") is None:
                                    st.caption(
                                        "Set this player’s AC in their Edit name, stats & notes panel "
                                        "to show hit or miss results."
                                    )

                            for collection, entries in (
                                ("actions", creature.get("actions", [])),
                                ("reactions", creature.get("reactions", [])),
                                (
                                    "legendary_actions",
                                    creature.get("legendary_actions", []),
                                ),
                            ):
                                for action_index, action in enumerate(entries):
                                    recharge_key = f"{collection}:{action_index}"
                                    recharge_on = action.get("recharge_on", [])
                                    recharge_available = recharge_tokens.get(
                                        recharge_key, True
                                    )
                                    roll_button_key = f"roll-{participant['id']}-{collection}-{action_index}"
                                    last_roll = st.session_state.get("last_roll")
                                    action_label = f"{action['kind'].replace('_', ' ').title()}: {action['name']}"
                                    if recharge_on:
                                        status_icon = (
                                            "🔋" if recharge_available else "⏳"
                                        )
                                        action_label = (
                                            f"{status_icon} Recharge · {action_label}"
                                        )
                                    with st.expander(
                                        action_label,
                                        expanded=bool(
                                            last_roll
                                            and last_roll.get("encounter_id")
                                            == encounter_id
                                            and last_roll.get("button_key")
                                            == roll_button_key
                                        ),
                                    ):
                                        st.write(
                                            action["description"]
                                            or "No description provided."
                                        )
                                        if action.get("damage"):
                                            st.caption(
                                                "Damage: "
                                                + " · ".join(
                                                    f"{entry['dice']} {entry['damage_type']}"
                                                    for entry in action["damage"]
                                                )
                                            )
                                        if action.get("multiattack"):
                                            sequence = ", ".join(
                                                f"{step['count']}× {step['action']}"
                                                for step in action["multiattack"]
                                            )
                                            st.caption(
                                                f"Sequence: {sequence} · spends one Action"
                                            )
                                        if recharge_on:
                                            st.markdown(
                                                _token_markup(
                                                    "Recharge",
                                                    "🔄",
                                                    int(recharge_available),
                                                    1,
                                                ),
                                                unsafe_allow_html=True,
                                            )
                                            st.caption(
                                                "Recharge on d6: "
                                                + ", ".join(
                                                    str(value) for value in recharge_on
                                                )
                                            )
                                            recharge_result = recharge_rolls.get(
                                                recharge_key
                                            )
                                            if recharge_result:
                                                state = (
                                                    "recharged"
                                                    if recharge_result["ready"]
                                                    else "still cooling down"
                                                )
                                                st.caption(
                                                    f"Round {recharge_result['round']} recharge check: "
                                                    f"d6 {recharge_result['roll']} · {state}"
                                                )
                                        if (
                                            action.get("attack_bonus") is not None
                                            or action.get("damage")
                                            or action.get("multiattack")
                                            or recharge_on
                                        ):
                                            kind = (
                                                action.get("kind", "action")
                                                .casefold()
                                                .replace(" ", "_")
                                                .replace("-", "_")
                                            )
                                            resource = (
                                                "legendary_action"
                                                if collection == "legendary_actions"
                                                or "legendary" in kind
                                                else (
                                                    "reaction"
                                                    if collection == "reactions"
                                                    else (
                                                        "bonus_action"
                                                        if "bonus" in kind
                                                        else (
                                                            "reaction"
                                                            if "reaction" in kind
                                                            else "action"
                                                        )
                                                    )
                                                )
                                            )
                                            cost = (
                                                action.get("cost", 1)
                                                if resource == "legendary_action"
                                                else 1
                                            )
                                            swarm_roll_count = (
                                                min(
                                                    len(living_swarm_members),
                                                    resources.get(resource, 0) // cost,
                                                )
                                                if swarm_members
                                                else 1
                                            )
                                            swarm_action_cost = cost * swarm_roll_count
                                            if st.button(
                                                (
                                                    "🎲 Roll Multiattack · use Action"
                                                    if action.get("multiattack")
                                                    else (
                                                        f"Use {resource.replace('_', ' ').title()}"
                                                        if recharge_on
                                                        and action.get("attack_bonus")
                                                        is None
                                                        and not action.get("damage")
                                                        else f"🎲 Roll and use {resource.replace('_', ' ').title()}"
                                                    )
                                                )
                                                + (
                                                    f" · {swarm_action_cost} tokens"
                                                    if swarm_action_cost > 1
                                                    else ""
                                                ),
                                                key=roll_button_key,
                                                disabled=resources.get(resource, 0)
                                                < swarm_action_cost
                                                or (
                                                    bool(swarm_members)
                                                    and not living_swarm_members
                                                )
                                                or swarm_roll_count == 0
                                                or (
                                                    bool(recharge_on)
                                                    and not recharge_available
                                                ),
                                                type="primary",
                                            ):
                                                result = api(
                                                    "POST",
                                                    f"/api/encounters/{encounter_id}/participants/{participant['id']}/roll",
                                                    json={
                                                        "collection": collection,
                                                        "action_index": action_index,
                                                        "target_ac": (
                                                            target["armor_class"]
                                                            if target
                                                            else None
                                                        ),
                                                        "target_name": (
                                                            target["name"]
                                                            if target
                                                            else None
                                                        ),
                                                    },
                                                )
                                                if result:
                                                    st.session_state["last_roll"] = {
                                                        "encounter_id": encounter_id,
                                                        "button_key": roll_button_key,
                                                        "result": result,
                                                    }
                                                    refresh()
                                            last_roll = st.session_state.get(
                                                "last_roll"
                                            )
                                            if (
                                                last_roll
                                                and last_roll.get("encounter_id")
                                                == encounter_id
                                                and last_roll.get("button_key")
                                                == roll_button_key
                                            ):
                                                if last_roll.get("result"):
                                                    _render_roll_result(
                                                        last_roll["result"]
                                                    )
                                                elif last_roll.get("text"):
                                                    st.success(last_roll["text"])
                if st.button("Delete encounter", key="delete-encounter"):
                    api("DELETE", f"/api/encounters/{encounter_id}")
                    refresh()
        else:
            st.markdown("### Run a fight at the table")
            st.write(
                "Create an encounter, add the party and creatures, then track turns, hit points, conditions, and notes in one place."
            )
            st.markdown(
                "**No monsters yet?** Add one in the compendium or import a JSON bundle."
            )

with compendium_tab:
    st.subheader("Your monster compendium")
    st.caption(
        "Imported stat blocks stay on this device, with their source and license details attached."
    )
    query = st.text_input("Search creatures", placeholder="Name")
    monsters = (
        api("GET", "/api/monsters", params={"q": query} if query else {}) or {}
    ).get("monsters", [])
    st.caption(
        f"{len(monsters)} creature{'s' if len(monsters) != 1 else ''} in your compendium"
    )
    if monsters:
        for monster in monsters:
            portrait_col, details_col = st.columns([0.8, 8])
            portrait = _portrait_source(monster)
            if portrait:
                portrait_col.image(portrait, width=72)
            else:
                portrait_col.markdown(f"### {monster.get('icon', '🐉')}")
            with details_col:
                with st.expander(
                    f"{monster['name']} · {monster['challenge_rating']} CR"
                ):
                    if portrait:
                        st.image(portrait, width=220)
                    if monster.get("description"):
                        st.markdown("**Description**")
                        st.write(monster["description"])
                    st.caption(
                        f"{monster['size']} {monster['creature_type']} · AC {monster['armor_class']} · {monster['hit_points']} HP · {monster['speed']}"
                    )
                    for label, key in (
                        ("Saving Throws", "saving_throws"),
                        ("Skills", "skills"),
                        ("Condition Immunities", "condition_immunities"),
                        ("Senses", "senses"),
                        ("Languages", "languages"),
                    ):
                        if monster.get(key):
                            st.write(f"**{label}:** {monster[key]}")
                    st.write(
                        f"**Source:** {monster['source']} · **License:** {monster['license']}"
                    )
                    if monster.get("attribution"):
                        st.caption(monster["attribution"])
                    if monster.get("combat_behavior"):
                        st.markdown("**Combat Behaviour**")
                        st.write(monster["combat_behavior"])
                    if monster.get("abilities"):
                        st.write(
                            " · ".join(
                                f"{key.upper()} {value}"
                                for key, value in monster["abilities"].items()
                            )
                        )
                    for section, key in (
                        ("Traits", "traits"),
                        ("Actions", "actions"),
                        ("Reactions", "reactions"),
                        ("Legendary actions", "legendary_actions"),
                    ):
                        if monster.get(key):
                            st.markdown(f"**{section}**")
                            for action in monster[key]:
                                st.write(
                                    f"**{action['name']}** — {action['description']}"
                                )
                    portrait_upload = st.file_uploader(
                        "Add or replace portrait (PNG, JPEG, WebP; max 8 MB)",
                        type=["png", "jpg", "jpeg", "webp"],
                        key=f"portrait-upload-{monster['id']}",
                    )
                    if portrait_upload and st.button(
                        "Save portrait", key=f"portrait-save-{monster['id']}"
                    ):
                        if _upload_portrait(monster["id"], portrait_upload):
                            refresh()
                if st.button("Remove creature", key=f"delete-monster-{monster['id']}"):
                    api("DELETE", f"/api/monsters/{monster['id']}")
                    refresh()
    else:
        st.info(
            "No creatures saved yet. Open **Add monsters** to browse the SRD or import a bundle."
        )

with battlevision_tab:
    render_battlevision(api)

with spells_tab:
    st.subheader("Spellbook")
    spell_name = st.text_input("Search by spell name", key="spell-query")
    if spell_name:
        spells = (api("GET", "/spells", params={"name": spell_name}) or {}).get(
            "spells", []
        )
        for spell in spells:
            with st.expander(
                f"{spell['name']} · Level {spell['level']} · {spell['school']}",
                expanded=True,
            ):
                st.caption(
                    f"{spell.get('casting_time', '')} · {spell.get('range', '')} · {spell.get('duration', '')}"
                )
                st.write(spell.get("description", ""))
        if not spells:
            st.info("No matching spells found.")

with loot_tab:
    st.subheader("Loot generator")
    rarity = st.selectbox(
        "Rarity", ["common", "uncommon", "rare", "very rare", "legendary"]
    )
    amount = st.slider("Number of items", 1, 10, 3)
    if st.button("Generate loot", type="primary"):
        items = (
            api("GET", "/loot", params={"rarity": rarity, "amount": amount}) or {}
        ).get("items", [])
        for item in items:
            st.write(f"- {item}")
