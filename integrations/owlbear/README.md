# Owlbear Rodeo sync and DM suggestions

This local development extension reads the active Owlbear square grid, character tokens, map image, and wall lines. It sends one map snapshot to BattleVision; token and wall updates are then sent while the extension popover remains open. It reads scene state through the [Owlbear Rodeo SDK](https://docs.owlbear.rodeo/extensions/apis/scene/items/).

For a tester-oriented walkthrough, see the [BattleVision Owlbear setup guide](../../docs/battlevision/README.md). For the implemented libraries, image-processing steps, geometry, and data flow, see the [technical overview](../../docs/battlevision/TECHNICAL_OVERVIEW.md).

## Start it locally

Requirements: Node.js 18 or newer, the DM Toolbox Python environment, and Owlbear Rodeo open in the same browser on this computer.

1. Start the toolbox from the repository root with `python run.py`.
2. In a second terminal, start the extension. This compiles the SDK into a single browser script before serving the extension:

   ```powershell
   cd integrations/owlbear
   npm.cmd ci
   npm.cmd run dev
   ```

If you change the extension source while Vite is already running, rebuild with `npm.cmd run build` and reopen the Owlbear popover.

3. In Owlbear Rodeo, open your profile's **Add Extension** flow and use this manifest URL:

   ```text
   http://127.0.0.1:5173/manifest.json
   ```

4. Enable **DM Toolbox Sync** in a room with an open square-grid scene. Open the extension popover, enter the local Toolbox API if needed, and press **Connect, upload map and suggest blockers**. If the scene has one map image, the extension selects it automatically. If it has more than one, choose the map first. The extension connects to the Toolbox, uploads the selected map and suggests possible blockers in one run. Orange cells are visual candidates from Lab color and Canny edge analysis. Review the overlay on the Owlbear map, use **Select all candidates** if appropriate, uncheck false positives, then press **Confirm checked blockers**. The cell boxes disappear after confirmation; confirmed cells remain active for line-of-sight suggestions.
5. In **Check targets**, choose a creature, select the enemy tokens to check, and enter the attack range. Press **Show target rings on map**. Green rings indicate targets within range with clear line of sight; red rings indicate targets that are out of range or blocked. The attacker's selection stays fixed when Owlbear sends movement updates. The list distinguishes distance from Owlbear walls and confirmed obstacle cells. Owlbear token movement refreshes these results while the popover remains open.
6. Expand **Optional: sync token positions to a combat encounter** to choose an encounter, review token matches, and press **Sync selected positions**.

If the app uses another API port or host, change the API address in the extension. For this first version the API must be reachable at `localhost` or `127.0.0.1`. The default API CORS allowlist permits the local Vite development origin; set `TOOLBOX_CORS_ORIGINS` to a comma-separated list if the extension is served from another trusted origin.

## Scope and safety

- Square grids only. Owlbear's zoom level does not affect its scene coordinates.
- Character-layer items with names are listed. Exact name matches are preselected; review every match before syncing, especially if you have multiple creatures with the same name.
- Sync is manual and explicit. It patches token `map_position` and, when present as numeric `initiative` in the Owlbear item's metadata, initiative. HP, conditions, notes, and action resources are unchanged.
- Token positions are snapped to square-grid cell centres. The stored X/Y values are grid-cell coordinates, and cell scale is read from the Owlbear scene.
- The map image must be readable by the extension in the browser (CORS enabled). If Owlbear cannot provide its pixels, the extension reports the failure; the older screenshot workflow remains available.
- Map images, grid calibration, token positions, and wall lines are held in local API memory only. They are not written into the campaign database. The API retains only the latest submitted Owlbear scene until it is replaced or the server restarts.
- The extension checks explicit Owlbear wall lines and confirmed image-texture cells for the selected attacker and targets. Visual suggestions are not semantic terrain recognition, and neither result decides whether a creature is Hidden.
- Visual obstruction candidates are capped at the 40 highest-edge cells, excluding cells that contain a token. The DM must select the true blockers. Confirmed cells live in the local API's in-memory scene snapshot and are lost if the API restarts or a new map snapshot is sent.
- Orange candidate cells and range rings are temporary local Owlbear items visible only to the DM using the extension. Confirmed blocker cells remain in the local API snapshot without being drawn as boxes. These overlays do not alter shared encounter data. Hide overlays with **Hide toolbox overlay**.
- Range uses square-grid 5e Chebyshev distance. This is an advisory first version; it does not account for elevation, creature size, partial cover, or hidden status. The extension never blocks an attack.
- Live position refresh is active while the Owlbear extension popover is open. Reopen it after a browser reload; the selected map is remembered in that browser.
- Hex/isometric grids, identity inference, and public hosting are not included.
- The local API has no account authentication. Keep the API bound to localhost and use this prototype only from your own machine. Do not expose the API port to the internet or a shared network.

The Owlbear extension SDK is documented at <https://docs.owlbear.rodeo/extensions/getting-started/>. Owlbear's Vite tutorial explains the local manifest workflow and its development-server CORS configuration.
