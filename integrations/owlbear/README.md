# Owlbear Rodeo sync (first version)

This local development extension reads the active Owlbear square grid, character tokens, map image, and wall lines. It can send one map snapshot to BattleVision; token and wall updates are then sent while the extension popover remains open. It reads scene state through the [Owlbear Rodeo SDK](https://docs.owlbear.rodeo/extensions/apis/scene/items/).

## Start it locally

Requirements: Node.js 18 or newer, the DM Toolbox Python environment, and Owlbear Rodeo open in the same browser on this computer.

1. Start the toolbox from the repository root with `python run.py`.
2. In a second terminal, start the extension. This compiles the SDK into a single browser script before serving the extension:

   ```powershell
   cd integrations/owlbear
   npm.cmd install
   npm.cmd run dev
   ```

If you change the extension source while Vite is already running, rebuild with `npm.cmd run build` and reopen the Owlbear popover.

3. In Owlbear Rodeo, open your profile's **Add Extension** flow and use this manifest URL:

   ```text
   http://127.0.0.1:5173/manifest.json
   ```

4. Enable **DM Toolbox Sync** in a room with an open square-grid scene. Open the extension popover, connect to the Toolbox, choose a map image, and press **Send map to BattleVision**. Then open the toolbox's **BattleVision** tab and choose **Latest Owlbear map**. No screenshot or grid measurement is needed for this path.
5. For encounter position sync, choose an encounter, review token matches, and press **Sync selected positions** as before.

If the app uses another API port or host, change the API address in the extension. For this first version the API must be reachable at `localhost` or `127.0.0.1`. The default API CORS allowlist permits the local Vite development origin; set `TOOLBOX_CORS_ORIGINS` to a comma-separated list if the extension is served from another trusted origin.

## Scope and safety

- Square grids only. Owlbear's zoom level does not affect its scene coordinates.
- Character-layer items with names are listed. Exact name matches are preselected; review every match before syncing, especially if you have multiple creatures with the same name.
- Sync is manual and explicit. It patches token `map_position` and, when present as numeric `initiative` in the Owlbear item's metadata, initiative. HP, conditions, notes, and action resources are unchanged.
- Token positions are snapped to square-grid cell centres. The stored X/Y values are grid-cell coordinates, and cell scale is read from the Owlbear scene.
- The map image must be readable by the extension in the browser (CORS enabled). If Owlbear cannot provide its pixels, the extension reports the failure; the older screenshot workflow remains available.
- Map images, grid calibration, token positions, and wall lines are held in local API memory only. They are not written into the campaign database. The API retains only the latest submitted Owlbear scene until it is replaced or the server restarts.
- BattleVision checks explicit Owlbear wall lines directly and separately shows a coarse image-texture obstruction hint. That hint is not semantic terrain recognition, and neither result decides whether a creature is Hidden.
- Live position refresh is active while the Owlbear extension popover is open. Reopen it after a browser reload; the selected map is remembered in that browser.
- Hex/isometric grids, identity inference, and public hosting are not included.
- The local API has no account authentication. Keep the API bound to localhost and use this prototype only from your own machine. Do not expose port 8000 to the internet or a shared network.

The Owlbear extension SDK is documented at <https://docs.owlbear.rodeo/extensions/getting-started/>. Owlbear's Vite tutorial explains the local manifest workflow and its development-server CORS configuration.
