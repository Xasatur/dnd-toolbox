"""Adapter for importing open 2014 SRD creatures from the 5e SRD API."""

from __future__ import annotations

import re
from typing import Any

import requests

API_ROOT = "https://www.dnd5eapi.co/api/2014"
SOURCE = "5e SRD API (2014 System Reference Document)"
LICENSE = "Creative Commons Attribution 4.0 International (CC BY 4.0)"
ATTRIBUTION = (
    "This work includes material taken from System Reference Document 5.1 (SRD 5.1) by "
    "Wizards of the Coast LLC, available at https://dnd.wizards.com/resources/systems-reference-document. "
    "The SRD 5.1 is licensed under CC BY 4.0: https://creativecommons.org/licenses/by/4.0/"
)


class SrdApiError(RuntimeError):
    pass


def search_monsters(query: str) -> list[dict[str, str]]:
    try:
        response = requests.get(
            f"{API_ROOT}/monsters", params={"name": query}, timeout=12
        )
        response.raise_for_status()
        return response.json().get("results", [])
    except (requests.RequestException, ValueError) as error:
        raise SrdApiError(f"Could not reach the SRD source: {error}") from error


def get_monster(slug: str) -> dict[str, Any]:
    if not re.fullmatch(r"[a-z0-9-]+", slug):
        raise SrdApiError("Invalid SRD creature identifier")
    try:
        response = requests.get(f"{API_ROOT}/monsters/{slug}", timeout=12)
        response.raise_for_status()
        raw = response.json()
    except (requests.RequestException, ValueError) as error:
        raise SrdApiError(f"Could not load the SRD creature: {error}") from error

    ac_entries = raw.get("armor_class") or []
    armor_class = next((entry["value"] for entry in ac_entries if "value" in entry), 10)
    speed = raw.get("speed") or {}
    speed_text = ", ".join(f"{key} {value}" for key, value in speed.items()) or "30 ft."
    ability_names = {
        "strength": "str",
        "dexterity": "dex",
        "constitution": "con",
        "intelligence": "int",
        "wisdom": "wis",
        "charisma": "cha",
    }
    abilities = {short: raw[key] for key, short in ability_names.items() if key in raw}

    def recharge_rolls(entry: dict[str, Any], description: str) -> list[int]:
        usage = entry.get("usage") or {}
        if isinstance(usage, dict) and usage.get("type") == "recharge":
            minimum = int(usage.get("min_value", 5))
            if 1 <= minimum <= 6:
                return list(range(minimum, 7))
        match = re.search(
            r"\brecharge\s*\(?\s*([1-6])(?:\s*[-–]\s*([1-6]))?",
            f"{entry.get('name', '')} {description}",
            re.IGNORECASE,
        )
        if not match:
            return []
        first = int(match.group(1))
        last = int(match.group(2) or first)
        return list(range(first, last + 1))

    def actions(entries: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
        normalized = []
        for entry in entries or []:
            description = entry.get("desc", "")
            action_kind = kind
            if kind == "action":
                lead = f"{entry['name']} {description}".casefold()
                if "bonus action" in lead[:100]:
                    action_kind = "bonus_action"
                elif "reaction" in lead[:100]:
                    action_kind = "reaction"
            damage = [
                {
                    "dice": item["damage_dice"],
                    "damage_type": item.get("damage_type", {}).get("name", "damage"),
                }
                for item in (entry.get("damage") or [])
                if item.get("damage_dice")
            ]
            normalized_action = {
                "name": entry["name"],
                "description": description,
                "kind": action_kind,
                "attack_bonus": entry.get("attack_bonus"),
                "damage": damage,
                "cost": entry.get("cost", 1),
                "recharge_on": recharge_rolls(entry, description),
            }
            normalized.append(normalized_action)
        return normalized

    return {
        "name": raw["name"],
        "size": raw.get("size", "Unknown"),
        "creature_type": raw.get("type", "Unknown"),
        "alignment": raw.get("alignment", "Unspecified"),
        "armor_class": armor_class,
        "hit_points": max(raw.get("hit_points", 1), 1),
        "speed": speed_text,
        "challenge_rating": str(raw.get("challenge_rating", "Unknown")),
        "source": SOURCE,
        "license": LICENSE,
        "attribution": ATTRIBUTION,
        "image_url": (
            f"https://www.dnd5eapi.co{raw['image']}"
            if raw.get("image", "").startswith("/api/images/")
            else None
        ),
        "icon": "🐉",
        "abilities": abilities,
        "traits": actions(raw.get("special_abilities", []), "trait"),
        "actions": actions(raw.get("actions", []), "action"),
        "reactions": actions(raw.get("reactions", []), "reaction"),
        "legendary_actions": actions(
            raw.get("legendary_actions", []), "legendary action"
        ),
    }
