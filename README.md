# DM Toolbox

A local-first workspace for Dungeons & Dragons game masters. It combines an encounter tracker, a source-aware monster compendium, a spellbook, and a loot generator. FastAPI exposes the app's domain operations so later tools can connect without depending on the interface.

## Start locally

Python 3.10 or newer is required. On Windows PowerShell:

```powershell
cd dnd-toolbox
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install --no-deps -e .
Copy-Item .env.example .env
python run.py
```

Open the interface at <http://localhost:8501>. The API and interactive docs are at <http://localhost:8000> and <http://localhost:8000/docs>.

On macOS or Linux, activate the environment with `source .venv/bin/activate`. `python run.py` starts both local services and Ctrl+C stops them.

## Encounters

Create an encounter, add creatures from the compendium or add player characters, then track initiative, turns, rounds, HP, conditions, notes, and action tokens. Creature attacks use a roll button to roll the attack bonus against a selected combatant's AC and roll the imported damage dice on a hit. Tokens are spent by attack buttons or manually and refresh when the round advances. Encounter state is saved in `data/dnd_toolbox.sqlite3` and survives restarts.

## BattleVision prototype

Open the **BattleVision** tab, upload an Owlbear Rodeo screenshot, and run the OpenCV circular-token detector. Review its suggestions, correct pixel centres and labels, set the square-grid size/origin, inspect distances and targets in range, then export the result or explicitly sync selected positions to an encounter. Position sync preserves HP, initiative, conditions, and other combat state. Hough detections have no calibrated confidence score; every match and sync remains under DM control.

The detector, spatial calculations, and encounter adapter are under `src/battlevision/`. See [`src/battlevision/README.md`](src/battlevision/README.md) for method details and [`data/battlevision/annotations/README.md`](data/battlevision/annotations/README.md) for the planned academic dataset format. No trained YOLO model, labeled dataset, or evaluation results are included yet.

Creature actions in imported stat blocks are presented as references; the app does not execute imported code. Existing spell, loot, and CLI modules remain available.

## Monster data and imports

The compendium accepts JSON bundles. Include source and license metadata with every bundle. Import only material you created, have permission to use, or that is explicitly distributed under the stated license. The app does not scrape books or copy protected material from external APIs.

```json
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
      "abilities": {"str": 14, "dex": 15, "con": 12, "int": 3, "wis": 12, "cha": 6},
      "traits": [],
      "actions": [
        {"name": "Bite", "description": "Describe the action.", "kind": "action",
         "attack_bonus": 5, "damage": [{"dice": "1d6+3", "damage_type": "piercing"}]}
      ],
      "legendary_actions": []
    }
  ]
}
```

Use **Add monsters** for one-click imports of common creatures, searches of the open 2014 SRD API, or JSON bundle uploads. SRD imports keep source, license, and attribution metadata. Other source adapters can map permitted content to the same format; combat and encounter state do not depend on where a creature came from. Open **Compendium** to browse saved stat blocks.

The external source is the [5e SRD API](https://docs.dnd5eapi.co/faq); its 2014 endpoint contains SRD material. The [SRD 5.1 attribution and license](https://dnd.wizards.com/resources/systems-reference-document) are included on imported records.

## API overview

- `GET /api/monsters?q=...` — search the compendium
- `POST /api/monsters/import` — import a validated JSON bundle
- `GET /api/sources/srd/monsters?q=...` and `POST /api/sources/srd/monsters/{slug}` — search and import open 2014 SRD creatures (internet required)
- `GET /api/encounters` and `POST /api/encounters` — list and create encounters
- `POST /api/encounters/{id}/participants` — add a player or creature
- `PATCH /api/encounters/{id}/participants/{participant_id}` — update HP, initiative, conditions, notes, or a confirmed `map_position`
- `POST /api/encounters/{id}/participants/{participant_id}/roll` — roll a stat-block action and spend its matching token
- `POST /api/encounters/{id}/participants/{participant_id}/resources/{resource}` — manually spend an action token
- `POST /api/encounters/{id}/next-turn` — advance initiative; increment the round at the end
- `GET /spells` and `GET /loot` — existing spell and loot features

The local API is intended for trusted local use. It does not include user accounts or remote access controls.

## Configuration and data

`.env` is local and ignored by Git. Copy `.env.example` to create it. Available settings:

```dotenv
LOOT_FILE=data/loot.json
DND_TOOLBOX_DB=data/dnd_toolbox.sqlite3
TOOLBOX_API_HOST=127.0.0.1
TOOLBOX_API_PORT=8000
TOOLBOX_UI_PORT=8501
TOOLBOX_API_URL=http://127.0.0.1:8000
```

The SQLite database stores imported monsters and encounter state. Back up `data/dnd_toolbox.sqlite3` to preserve your local campaign data.

## Docker

```bash
docker build -t dm-toolbox .
docker run --rm -p 8000:8000 -p 8501:8501 -v dm-toolbox-data:/app/data dm-toolbox
```

The named volume keeps the local database across container restarts.

## Development commands

```bash
python -m pytest tests
python -m black src
python -m flake8 src
```
