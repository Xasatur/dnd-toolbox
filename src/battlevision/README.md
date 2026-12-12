# BattleVision implementation notes

BattleVision is a reviewed-map-data workflow inside the existing Streamlit and FastAPI app. It can use Owlbear scene data directly or a manual screenshot; it does not start a separate inference service.

## Implemented pipeline

1. `load_screenshot` accepts PNG/JPEG files up to 10 MB and 50 megapixels, checks the decoded image format and dimensions, and keeps the original pixel size.
2. `HoughTokenDetector` converts RGB to grayscale, applies a 9×9 Gaussian blur (sigma 2), and runs OpenCV `HoughCircles` (`HOUGH_GRADIENT`, `dp=1.2`). Minimum spacing, edge threshold, accumulator threshold, and radius bounds are adjustable in the UI.
3. Each circle becomes a `TokenDetection` with pixel centre/radius, generic label, `unknown` category, and `confidence=None`. The detector does not identify creature art or estimate an uncalibrated probability.
4. The DM can edit label, category, and pixel coordinates; uncheck false positives; and add missed circles manually. The preview overlays category colors on the original image, with an optional calibrated grid.
5. `spatial.py` maps centres to square-grid coordinates with `floor((pixel - origin) / cell_size)`, calculates pairwise distance, and supports Chebyshev, 5-10-5, and Euclidean distance.
6. The reviewed result can be exported as JSON or linked to existing encounter participants. `adapter.py` builds position-only patches; the UI sends each patch to `PATCH /api/encounters/{id}/participants/{participant_id}` only after the DM presses **Confirm & sync positions**.
7. The experimental terrain tool splits the calibrated map into grid cells, skips the cell borders, and measures average Lab color and Canny edge density. It automatically highlights the most textured cells as possible obstructions; no group-count or group-label selection is required.
8. The Owlbear extension can send a map image, the map's image-grid DPI/offset, live token positions, and available wall line segments to the local API. BattleVision uses those values instead of asking for screenshot grid calibration. Line checks prefer Owlbear wall segments and add an automatic edge-density suggestion overlay for possible obstruction cells.
9. The Encounter Helper reuses that map snapshot when showing attack targets. It matches tokens by the extension's reviewed participant mapping (or exact name), marks likely obstructed targets, checks native wall segments, and warns before an attack roll. The map-texture hint is the upper fifth of grid cells by Canny edge density, so it is intentionally advisory.

## Data and state boundaries

- BattleVision owns screenshot pixels, detected token candidates, categories, and grid coordinates.
- The encounter service owns participant IDs, HP, initiative, conditions, and combat actions.
- Sync reuses selected participant IDs and writes only `map_position` (`x`, `y`, `feet_per_cell`, `grid_type`). Unmatched or unchecked detections are skipped.
- Screenshots and draft detections are held in the Streamlit session, not persisted to SQLite. The latest Owlbear snapshot is held in local API memory, not persisted to SQLite. Download reviewed JSON to keep an analysis.

## Spatial conventions

- Grid origin is the pixel coordinate of a grid intersection and may lie outside a cropped screenshot.
- A token centre belongs to the cell returned by flooring its offset from the origin divided by the calibrated cell size.
- 5e standard uses Chebyshev distance (one diagonal cell is 5 ft); the optional 5-10-5 variant alternates diagonal costs; Euclidean distance is available for comparison.
- Feet equal grid distance multiplied by the configurable feet-per-cell value.

## Limitations and next CVAI milestone

There is no automatic grid-line detector, trained YOLO model, identity recognition, or continuous tracking in the computer-vision pipeline. Hough can return false positives or miss tokens; the review/edit path is part of the intended workflow. For Owlbear Rodeo, a separate first-version SDK extension reads square-grid character positions directly; see [`integrations/owlbear/README.md`](../../integrations/owlbear/README.md). No annotated dataset or performance result is included. See [`data/battlevision/annotations/README.md`](../../data/battlevision/annotations/README.md) for annotation guidance; collect and split real screenshots by map/encounter before evaluating precision, recall, F1, centre error, and grid-cell assignment accuracy.

The terrain overlay ranks cells by Canny edge density and flags the most textured fifth as possible obstructions. This is not semantic recognition: it does not know what a wall, tree, or creature is and can flag decorative textures. Explicit Owlbear wall segments provide a stronger line-crossing signal, but line checks still ignore elevation, token size, cover rules, and the tabletop's Hidden condition. Review results manually.

