"""Streamlit interface for running encounters and managing the compendium."""

from __future__ import annotations

import json
import os

import requests
import streamlit as st
from src.ui.battlevision import render_battlevision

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


def refresh():
    st.rerun()


def _format_roll(result: dict) -> str:
    text = f"{result['action']}: "
    attack = result.get("attack")
    if attack:
        text += f"d20 {attack['d20']} + {attack['bonus']} = {attack['total']}"
        if attack.get("target_ac") is not None:
            outcome = (
                "critical hit"
                if attack["critical"]
                else "hit" if attack["hit"] else "miss"
            )
            text += f" vs {attack.get('target_name') or 'target'} (AC {attack['target_ac']}) — {outcome}"
        elif attack["critical"]:
            text += " — critical hit"
        else:
            text += " — target AC not set"
    if result.get("damage"):
        amounts = ", ".join(
            f"{damage['total']} {damage['damage_type']} ({damage['expression']}: "
            f"{', '.join(str(roll) for roll in damage['rolls'])}"
            f"{damage['modifier']:+d})"
            for damage in result["damage"]
        )
        text += f" · Damage: {amounts}"
    text += f" · spent {result['spent']} {result['resource'].replace('_', ' ')} token"
    if result["spent"] != 1:
        text += "s"
    return text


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
        "Import open SRD creatures in one click, search the full SRD, or bring in a JSON bundle you have rights to use."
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

    with st.expander("Import your own JSON bundle"):
        st.write(
            "Use content you created, have permission to use, or that is explicitly available under its stated license."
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

    with st.expander("Show the JSON format"):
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
                                    "name": "Bite",
                                    "description": "Describe the action.",
                                    "kind": "action",
                                    "attack_bonus": 5,
                                    "damage": [
                                        {"dice": "1d6+3", "damage_type": "piercing"}
                                    ],
                                }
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
    left, main = st.columns([1, 2.3], gap="large")
    with left:
        st.subheader("Your encounters")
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
            with st.form("add_participant", clear_on_submit=True):
                options = {"Player character / custom": None}
                options.update(
                    {
                        f"{m['icon']} {m['name']} · {m['challenge_rating']} CR": m
                        for m in monsters
                    }
                )
                selected = st.selectbox("Add a creature", list(options))
                template = options[selected]
                participant_name = st.text_input(
                    "Name", value=template["name"] if template else ""
                )
                a, b = st.columns(2)
                initiative = a.number_input(
                    "Initiative", min_value=-100, max_value=100, value=0
                )
                max_hp = b.number_input(
                    "Hit points",
                    min_value=1,
                    max_value=100000,
                    value=template["hit_points"] if template else 10,
                )
                add = st.form_submit_button("Add to initiative", type="primary")
            if add:
                if not participant_name.strip():
                    st.warning("Enter a name for this combatant.")
                else:
                    api(
                        "POST",
                        f"/api/encounters/{encounter_id}/participants",
                        json={
                            "monster_id": template["id"] if template else None,
                            "name": participant_name.strip(),
                            "initiative": initiative,
                            "max_hp": max_hp,
                            "armor_class": (
                                template["armor_class"] if template else None
                            ),
                        },
                    )
                    refresh()

    with main:
        if encounter_id:
            encounter = api("GET", f"/api/encounters/{encounter_id}")
            if encounter:
                active = encounter["active_participant"]
                header, controls = st.columns([2, 1])
                header.subheader(encounter["name"])
                header.caption(f"Round {encounter['round']} · Initiative order")
                st.caption(
                    "Action tokens refresh when initiative wraps into the next round."
                )
                last_roll = st.session_state.get("last_roll")
                if last_roll and last_roll.get("encounter_id") == encounter_id:
                    st.success(last_roll["text"])
                if controls.button(
                    "Next turn →",
                    type="primary",
                    use_container_width=True,
                    disabled=not encounter["participants"],
                ):
                    api("POST", f"/api/encounters/{encounter_id}/next-turn")
                    refresh()

                if not encounter["participants"]:
                    st.info(
                        "Add combatants from the compendium or create a player character."
                    )
                for participant in encounter["participants"]:
                    current = participant["id"] == active
                    title = f"{'▶ ' if current else ''}{participant['name']}"
                    with st.container(border=True):
                        top, remove_col = st.columns([5, 1])
                        top.markdown(f"### {title}")
                        status = [
                            f"HP {participant['current_hp']}/{participant['max_hp']}",
                            f"Initiative {participant['initiative']}",
                        ]
                        if participant.get("armor_class") is not None:
                            status.append(f"AC {participant['armor_class']}")
                        if participant.get("map_position"):
                            position = participant["map_position"]
                            status.append(f"Map ({position['x']}, {position['y']})")
                        if participant.get("conditions"):
                            status.extend(participant["conditions"])
                        top.caption(" · ".join(status))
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
                        with st.expander("Edit HP, conditions & notes"):
                            with st.form(f"participant-{participant['id']}"):
                                hp_col, initiative_col = st.columns(2)
                                hp = hp_col.number_input(
                                    "Current HP",
                                    0,
                                    participant["max_hp"],
                                    participant["current_hp"],
                                    key=f"hp-{participant['id']}",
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
                                save = st.form_submit_button("Save combatant")
                            if save:
                                api(
                                    "PATCH",
                                    f"/api/encounters/{encounter_id}/participants/{participant['id']}",
                                    json={
                                        "current_hp": hp,
                                        "initiative": init,
                                        "conditions": [
                                            value.strip()
                                            for value in conditions.split(",")
                                            if value.strip()
                                        ],
                                        "notes": notes,
                                    },
                                )
                                refresh()
                        creature = participant.get("monster")
                        if creature:
                            targets = [
                                item
                                for item in encounter["participants"]
                                if item["id"] != participant["id"]
                                and item.get("armor_class") is not None
                            ]
                            target = None
                            attack_actions = [
                                action
                                for action in creature.get("actions", [])
                                + creature.get("legendary_actions", [])
                                + creature.get("reactions", [])
                                if action.get("attack_bonus") is not None
                                or action.get("damage")
                            ]
                            if attack_actions and targets:
                                target_labels = {
                                    f"{item['name']} · AC {item['armor_class']} · {item['id'][:4]}": item
                                    for item in targets
                                }
                                target_label = st.selectbox(
                                    "Attack target",
                                    list(target_labels),
                                    key=f"target-{participant['id']}",
                                )
                                target = target_labels[target_label]

                            for collection, entries in (
                                ("actions", creature.get("actions", [])),
                                ("reactions", creature.get("reactions", [])),
                                (
                                    "legendary_actions",
                                    creature.get("legendary_actions", []),
                                ),
                            ):
                                for action_index, action in enumerate(entries):
                                    with st.expander(
                                        f"{action['kind'].replace('_', ' ').title()}: {action['name']}"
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
                                        if action.get(
                                            "attack_bonus"
                                        ) is not None or action.get("damage"):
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
                                            if st.button(
                                                f"🎲 Roll and use {resource.replace('_', ' ').title()}"
                                                + (
                                                    f" · {cost} tokens"
                                                    if cost > 1
                                                    else ""
                                                ),
                                                key=f"roll-{participant['id']}-{collection}-{action_index}",
                                                disabled=resources.get(resource, 0)
                                                < cost,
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
                                                        "text": _format_roll(result),
                                                    }
                                                    refresh()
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
            with st.expander(
                f"{monster['icon']} {monster['name']} · {monster['challenge_rating']} CR"
            ):
                st.caption(
                    f"{monster['size']} {monster['creature_type']} · AC {monster['armor_class']} · {monster['hit_points']} HP · {monster['speed']}"
                )
                st.write(
                    f"**Source:** {monster['source']} · **License:** {monster['license']}"
                )
                if monster.get("attribution"):
                    st.caption(monster["attribution"])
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
                            st.write(f"**{action['name']}** — {action['description']}")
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
