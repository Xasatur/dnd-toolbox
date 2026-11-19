# BattleVision prototype

BattleVision analyses one uploaded screenshot at a time. The MVP uses OpenCV preprocessing and the Hough Circle Transform to propose circular-token centres and radii. A shared `TokenDetector` interface leaves room for an independently trained detector later.

## Demo workflow

1. Open the BattleVision tab and upload a PNG or JPEG (maximum 10 MB / 30 megapixels).
2. Tune circle spacing, edge threshold, sensitivity, and radius limits, then analyse.
3. Review candidates in the editable table. Set labels/categories, correct pixel centres, add missed tokens, or uncheck false positives.
4. Set the square-grid cell size and origin, choose a distance rule, and inspect coordinates, pairwise distances, and targets in range.
5. Download the reviewed JSON or explicitly match detections to encounter participants and confirm a position-only sync.

The classical detector does not produce a calibrated confidence value, so its output uses `confidence: null`. Hough results are candidates, not identity predictions. The DM confirms all entity matches and synced positions. BattleVision updates only each selected participant's `map_position`; it never changes HP, conditions, initiative, or dice results.

## Spatial conventions

- The origin is the pixel coordinate of a grid intersection, including intersections outside a cropped screenshot.
- Pixel centres map to cells with `floor((pixel - origin) / cell_size)`.
- Distance is selectable: 5e standard (Chebyshev), 5-10-5 variant, or Euclidean.
- Feet are grid distance multiplied by the configurable feet-per-cell value.

## CVAI evaluation plan

No annotated dataset, trained YOLO weights, or benchmark results are included yet. Do not treat demo screenshots as measured evaluation. The annotation guidance and record shape are in [`data/battlevision/annotations/README.md`](../../data/battlevision/annotations/README.md). Build a dataset across multiple maps/encounters, split by map or encounter, and report precision/recall/F1 plus centre error and grid-cell accuracy before comparing Hough against a fine-tuned YOLO model.

