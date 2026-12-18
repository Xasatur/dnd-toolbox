# DM Toolbox

A local-first toolkit for Dungeon Masters. It includes an encounter tracker, source-aware monster compendium, spellbook, loot generator, and **BattleVision**, a computer-vision prototype that analyses tabletop screenshots.

## Quick start

Requires Python 3.10 or newer. From PowerShell in the project folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install --no-deps -e .
if (!(Test-Path .env)) { Copy-Item .env.example .env }
python run.py
```

With the sample configuration, open the app at <http://localhost:8501>; the API and its docs are at <http://localhost:8000> and <http://localhost:8000/docs>. This computer's local `.env` uses UI port 8502 and API port 8000.

On this computer, the local `.env` uses ports 8502 (toolbox UI) and 8001 (API). To start both plus the Owlbear extension together on Windows, use the **BattleVision** desktop toggle. It starts or stops the three local services and shows their URLs. The extension manifest is `http://127.0.0.1:5173/manifest.json`. `Start-BattleVision.bat` is also available to open visible service terminals for troubleshooting.

On macOS or Linux, activate the environment with `source .venv/bin/activate`. Run `python run.py`; Ctrl+C stops both local services.

## Features

### Encounters

Create encounters and add player characters or compendium creatures. Track initiative, rounds, HP, AC, conditions, and notes. Creature attack buttons use imported attack bonuses and damage dice, compare the roll to a selected target's AC, and spend the matching action token. Action, bonus-action, reaction, and legendary-action tokens can also be spent manually; the **Next round** button refreshes available tokens and returns initiative to the top of the order.

Roll results appear beneath the action button used and show damage for the DM to apply. The app does not automatically change a target's HP from an attack result.

Combatants can edit their name, initiative, AC, current HP, and maximum HP. The initiative list and sidebar links put the highest initiative first. Rechargeable actions use a ready/cooling-down token; after an action is used, the app rolls its configured d6 recharge threshold whenever the encounter enters a new round.

Add identical monsters together with **Swarm count** to keep the initiative list compact. The swarm takes one turn; each member has an individual HP tab, and group attack or Multiattack rolls once for each living member while spending their action tokens. Roll results remain separated by creature.

Encounters and imported stat blocks persist in `data/dnd_toolbox.sqlite3`. The existing spellbook and loot features remain available in their tabs and API routes.

### Monster compendium

Use **Add monsters** to one-click import Goblin, Orc, Wolf, or Skeleton from the open 2014 System Reference Document (SRD), search the SRD API, create a basic homebrew stat block, or import one or more complete stat blocks from JSON. SRD portraits use the source image URL when it provides one. Homebrew portraits can be uploaded from the create form or attached to an existing creature in **Compendium**. Uploaded art is stored under the ignored local `data/monster_images/` directory. The homebrew form supports ability scores, a trait, and a structured action with an optional attack bonus and damage dice, so the action works with the encounter roller. JSON import supports multiple actions, reactions, legendary actions, traits, and creatures; the app includes a sample schema beside the importer. Imported creatures keep their source, license, and attribution. **Compendium** is the searchable local library.

Only import material you created, have permission to use, or that is explicitly available under its stated license. The built-in external source serves open SRD content; it does not provide arbitrary book content. The [5e SRD API FAQ](https://docs.dnd5eapi.co/faq) describes the API data source, and imported SRD records include the attribution for [SRD 5.1](https://dnd.wizards.com/resources/systems-reference-document).

Creature actions are stored as data. Uploaded files do not execute code. Attack rolls require structured `attack_bonus` and `damage` fields; prose-only actions remain reference text. A Multiattack can define its component attacks with a `multiattack` list of `{ "action": "Bite", "count": 2 }` entries. The app rolls each component separately and spends the parent Action token once.

### BattleVision screenshot workflow

1. Open **BattleVision** and upload an Owlbear Rodeo screenshot in PNG or JPEG format (up to 10 MB and 50 megapixels).
2. Tune the circle-detector settings and analyse the image.
3. Review the overlay. Correct labels, categories, and pixel centres; uncheck false positives or add missed tokens manually.
4. Set grid-cell size, grid origin, feet per cell, and a distance rule. Inspect grid coordinates, pairwise distances, and potential targets in range.
5. Download the reviewed JSON or match detections to combatants in an existing encounter and press **Confirm & sync positions**.

The sync changes only each selected combatant's `map_position`. It preserves HP, initiative, conditions, and other combat state. The screenshot remains in the Streamlit session; it is not saved into the campaign database.

## BattleVision architecture and current limits

For the Owlbear Rodeo workflow, see the [BattleVision setup guide for testers (German)](docs/battlevision/README.md) and the [technical explanation of libraries, algorithms, and data flow (German)](docs/battlevision/TECHNICAL_OVERVIEW.md). The [extension developer notes](integrations/owlbear/README.md) cover local development and API details.

```mermaid
flowchart LR
    A[Owlbear screenshot] --> B[OpenCV Hough circle detector]
    B --> C[DM reviews and corrects candidates]
    C --> D[Grid mapping and distance analysis]
    D --> E[Reviewed JSON export]
    D -->|DM confirms entity matches| F[Encounter position adapter]
    F --> G[Existing encounter API]
    G --> H[(SQLite campaign state)]
```

The current detector uses grayscale conversion, Gaussian blur, and the Hough Circle Transform. It proposes circular-token centres and radii; it does not identify monsters from artwork. Hough output has no calibrated confidence score, so confidence is exported as `null`. Category and entity matches require DM review.

The screenshot workflow still requires manual grid calibration. Distance rules are selectable: 5e standard (diagonals count as 5 ft), 5-10-5 variant, or Euclidean. For Owlbear Rodeo scenes, the local extension reads square-grid tokens and follows their positions while its popover is open. It can suggest visually busy cells, lets the DM confirm blockers, and draws private range/line-of-sight hints; explicit position sync to an encounter remains manual. HP, conditions, and combat resources are not changed. See [Owlbear sync setup](integrations/owlbear/README.md).

There is no labeled evaluation dataset, trained YOLO model, or benchmark result in this repo yet. See [BattleVision implementation notes](src/battlevision/README.md) and the [annotation guide](data/battlevision/annotations/README.md) for the implemented method, dataset format, and evaluation plan. Do not present demo detections as measured model performance.

## Standalone BattleVision demos

The presentation demos and their sample images are in [`demos/battlevision`](demos/battlevision/README.md). Run the synthetic, repeatable demonstration with `python demos/battlevision/demo.py`; run the interactive Owlbear screenshot viewer with `python demos/battlevision/owlbear_demo.py`. Both use the project's virtual environment and operate independently of the running toolbox. Their assumptions and limitations are documented with the demos.

## API overview

FastAPI provides the app's local integration boundary:

- `GET /api/monsters?q=...` — search the local compendium
- `POST /api/monsters/import` — import a validated JSON bundle
- `GET /api/sources/srd/monsters?q=...` — search the open 2014 SRD (internet required)
- `POST /api/sources/srd/monsters/{slug}` — import one SRD creature
- `GET /api/encounters`, `POST /api/encounters` — list and create encounters
- `POST /api/encounters/{id}/participants` — add a player or creature
- `PATCH /api/encounters/{id}/participants/{participant_id}/swarm-members/{member_index}` — update an individual swarm member’s HP
- `PATCH /api/encounters/{id}/participants/{participant_id}` — update combat fields or a confirmed `map_position`
- `POST /api/encounters/{id}/participants/{participant_id}/roll` — roll a structured monster action and spend its token
- `POST /api/encounters/{id}/participants/{participant_id}/resources/{resource}` — manually spend a token
- `POST /api/encounters/{id}/next-round` — start the next round, refresh resources, and return to highest initiative
- `POST /api/encounters/{id}/next-turn` — advance one initiative turn (legacy endpoint)
- Owlbear extension browser access is limited by `TOOLBOX_CORS_ORIGINS` (localhost development origins by default)
- `GET /spells`, `GET /loot` — spellbook and loot endpoints

The local API has no user accounts or remote-access controls. By default, `run.py` binds it to `127.0.0.1`.

## Configuration and stored data

Copy `.env.example` to `.env` if you do not already have a local environment file. `.env`, `.venv`, Python caches, and the SQLite campaign database are excluded from Git.

```dotenv
LOOT_FILE=data/loot.json
DND_TOOLBOX_DB=data/dnd_toolbox.sqlite3
TOOLBOX_API_HOST=127.0.0.1
TOOLBOX_API_PORT=8000
TOOLBOX_UI_PORT=8501
TOOLBOX_API_URL=http://127.0.0.1:8000
TOOLBOX_CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

`TOOLBOX_CORS_ORIGINS` controls which browser origins may call the local API. Its default supports the local Owlbear extension development server.

Back up `data/dnd_toolbox.sqlite3` to preserve imported stat blocks and encounters. Uploaded BattleVision screenshots and detector settings are session-local; export the reviewed JSON if you want to keep an analysis.

## Docker

```bash
docker build -t dm-toolbox .
docker run --rm -p 8000:8000 -p 8501:8501 -v dm-toolbox-data:/app/data dm-toolbox
```

The named volume preserves SQLite data when the container is restarted.

## Development

```bash
python -m pytest tests
python -m black src tests
python -m flake8 src
```

Focused BattleVision checks: `python -m pytest tests/test_battlevision.py`.
