# BattleVision implementation notes

BattleVision is a screenshot-in, reviewed-map-data-out prototype inside the existing Streamlit and FastAPI app. It does not start a separate inference service.

## Implemented pipeline

1. `load_screenshot` accepts PNG/JPEG files up to 10 MB and 30 megapixels, checks the decoded image format and dimensions, and keeps the original pixel size.
2. `HoughTokenDetector` converts RGB to grayscale, applies a 9×9 Gaussian blur (sigma 2), and runs OpenCV `HoughCircles` (`HOUGH_GRADIENT`, `dp=1.2`). Minimum spacing, edge threshold, accumulator threshold, and radius bounds are adjustable in the UI.
3. Each circle becomes a `TokenDetection` with pixel centre/radius, generic label, `unknown` category, and `confidence=None`. The detector does not identify creature art or estimate an uncalibrated probability.
4. The DM can edit label, category, and pixel coordinates; uncheck false positives; and add missed circles manually. The preview overlays category colors on the original image, with an optional calibrated grid.
5. `spatial.py` maps centres to square-grid coordinates with `floor((pixel - origin) / cell_size)`, calculates pairwise distance, and supports Chebyshev, 5-10-5, and Euclidean distance.
6. The reviewed result can be exported as JSON or linked to existing encounter participants. `adapter.py` builds position-only patches; the UI sends each patch to `PATCH /api/encounters/{id}/participants/{participant_id}` only after the DM presses **Confirm & sync positions**.

## Data and state boundaries

- BattleVision owns screenshot pixels, detected token candidates, categories, and grid coordinates.
- The encounter service owns participant IDs, HP, initiative, conditions, and combat actions.
- Sync reuses selected participant IDs and writes only `map_position` (`x`, `y`, `feet_per_cell`, `grid_type`). Unmatched or unchecked detections are skipped.
- Screenshots and draft detections are held in the Streamlit session, not persisted to SQLite. Download reviewed JSON to keep an analysis.

## Spatial conventions

- Grid origin is the pixel coordinate of a grid intersection and may lie outside a cropped screenshot.
- A token centre belongs to the cell returned by flooring its offset from the origin divided by the calibrated cell size.
- 5e standard uses Chebyshev distance (one diagonal cell is 5 ft); the optional 5-10-5 variant alternates diagonal costs; Euclidean distance is available for comparison.
- Feet equal grid distance multiplied by the configurable feet-per-cell value.

## Limitations and next CVAI milestone

There is no automatic grid-line detector, trained YOLO model, identity recognition, continuous tracking, or Owlbear live connection. Hough can return false positives or miss tokens; the review/edit path is part of the intended workflow. No annotated dataset or performance result is included. See [`data/battlevision/annotations/README.md`](../../data/battlevision/annotations/README.md) for annotation guidance; collect and split real screenshots by map/encounter before evaluating precision, recall, F1, centre error, and grid-cell assignment accuracy.

