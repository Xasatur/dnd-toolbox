# BattleVision | Presenter Q&A

## Three distinctions to remember

1. **Pixels propose; the DM confirms.** Orange cells are hypotheses.
2. **The live SDK supplies positions.** Hough circles are for screenshots, not live tracking.
3. **Green means clear AND in range.** Red means at least one check failed, not that an attack is forbidden.

## Use case and design

**What is the actual problem?** A DM repeatedly has to count squares, trace sightlines and manage turns at the same time. Ordinary image maps do not encode every blocker. The tool aims to make those repeated checks cheaper without changing who makes the call.

**What is new if Owlbear already has walls or Peekaboo?** Authored walls remain the strongest geometry when available. BattleVision supplements them with a reviewable list of image-derived cells and adds an in-range/LoS result for a chosen set of targets. It does not claim to improve exact walls that the DM already marked.

**What is the main trade-off?** Fully manual is flexible but repetitive. Authoring walls takes setup time and gives precise geometry. Image candidates can reduce searching, but create review work and can miss plain obstacles. We have not measured where the hybrid saves net time.

**Why not train YOLO or a segmentation model?** No representative labelled map dataset, diverse art styles, and a short project. Classical features are fast to explain and debug. A trained model would not automatically solve rules interpretation either. Compare it against a sound baseline only once labels exist.

## Computer vision

**What exactly reaches the candidate list?** Use a cell interior with a 12% inset per axis; grayscale and 3×3 Gaussian smoothing come before Canny with thresholds 60/140. Edge density = nonzero edge pixels / crop pixels. Keep cells at or above max(0.08, the map’s 80th percentile), exclude occupied cells, sort by density, then cap at 40. This is not always exactly 20%, particularly with ties or the absolute floor.

**What does k-means actually do?** OpenCV groups four Lab/edge-feature clusters when enough cells are present (fewer for very small inputs). The screenshot analysis can colour groups on the map. The live suggestion endpoint computes features through the same function, but it doesn’t use the cluster labels to choose blockers; the shortlist uses edge density.

**Why Lab, Gaussian blur and Canny?** Lab separates lightness from colour components for visual grouping. Gaussian blur suppresses small brightness changes; Canny identifies strong changes and weak edges connected to strong edges. A printed grid or rich decoration can still contribute, so the crop excludes its border.

**What are likely false positives and negatives?** Carpet patterns, wood grain or clutter can have strong texture. A plain or thin wall may produce too few edge pixels; a true blocker can also fall below the 40-cell cap or be excluded by token occupancy. Existing authored walls remain an independent signal. The current live review can accept or reject candidates, not arbitrarily add a missed cell.

**How are tokens detected?** Live: labelled CHARACTER items via the Owlbear SDK, not image recognition. Screenshot: grayscale, 9×9 Gaussian blur and OpenCV gradient Hough circle voting, with tunable radius and thresholds. It can miss non-round tokens or find unrelated circles. The DM can review, add or correct detections; no species/class recognition or calibrated confidence is claimed.

## Geometry, architecture and state

**How is range calculated?** Chebyshev distance: max(abs(Δx), abs(Δy)) × feet per cell. At a scale of 5 feet, a target 3 columns and 2 rows away is 15 feet under this square-grid convention. The extension uses Owlbear's scale and a simple grid convention, not every optional rule.

**How is LoS decided?** A segment between the selected tokens is tested against explicit wall segments in scene coordinates. Separately, supercover traversal tests the grid cells touched by the ray against confirmed obstacles, excluding source and target cells. Either test can block. Geometry does not model partial cover, elevation, token footprint or Hidden.

**Why supercover?** A diagonal touching a grid corner hits both neighbouring side cells at the same boundary crossing; the traversal checks both. That is a conservative choice for confirmed cells and prevents an accidental pass-through. It can also be stricter than a table’s house rule; the DM can still decide differently.

**What happens when a token moves?** While the popover is open, Owlbear SDK item changes trigger a refresh; the position update is debounced by 350 ms. The extension sends changed token/wall geometry, not the map image again, and updates selected target results. That is scene-state synchronisation, not CV tracking or a frame-rate claim.

**What runs where?** Vite serves the local Owlbear extension. Owlbear SDK provides the active scene. Local FastAPI validates and stores the current snapshot in memory, and Python/OpenCV analyses the image. The browser extension handles target geometry and creates private local overlays. Streamlit is a separate screenshot and toolbox UI. See [technical overview](../battlevision/TECHNICAL_OVERVIEW.md).

**Can the overlay alter an encounter?** No, the advisory overlay does not modify combat state. Optional encounter sync is a separate manual action that can write reviewed positions and, if present in Owlbear metadata, initiative. It does not write HP, conditions or resources. Snapshot pixels and approved cells are kept in memory for the current map only.

**What would break the live demo?** Wrong localhost port, extension not enabled for the room, missing/cross-origin map image, wrong layers, absent labels, unsupported grid, or closed popover. See [setup and troubleshooting](../battlevision/README.md). Keep the API local; this prototype is not an authenticated public service.

## Evidence and next steps

**How accurate is it?** Unknown on real maps. In the documented synthetic baseline, all three expected centres fell within 5 px; one sightline was clear and one blocked. Moving/removing the wall changed the result as expected. This covered a controlled image path, not all art styles or the Owlbear extension.

**What did you actually test?** The four Python BattleVision unit tests passed on this checkout (pixel-to-grid calibration, distance rules, reviewed position adapter, image validation); JavaScript syntax checked cleanly. Those checks do not assert end-to-end behaviour or establish real-map accuracy. The live extension still needs a rehearsal on the presentation map.

**How would you evaluate it academically?** Split by source map or encounter before tuning. Measure candidate precision/recall against manually annotated blocker cells, then evaluate blocked/clear token-pair decisions against DM-labelled sightlines. Report false-clear and false-blocked separately. Compare manual, native walls and hybrid under equivalent cases; measure DM task time, corrections and perceived effort. Use more than one annotator where possible.

**What would you build next?** A way to add missed cells, persistent per-map review, and explicit UI reasons for uncertainty. Validate these on held-out maps before attempting partial cover, elevation or automated terrain labels.

## Code to open if asked

- [Current demo steps](../battlevision/README.md) and [technical walkthrough](../battlevision/TECHNICAL_OVERVIEW.md).
- [terrain.py](../../src/battlevision/terrain.py): `analyze_terrain`, `suggested_blocked_cells`.
- [main.js](../../integrations/owlbear/src/main.js): `tacticStatus`, `segmentsIntersect`, `cellsCrossed`, live updates and overlays.
- [app.py](../../src/api/app.py): snapshot, suggestion, confirmation and position-update endpoints; [detector.py](../../src/battlevision/detector.py): screenshot Hough detection.
- [Synthetic test output](../../demos/battlevision/results.json), [demo documentation](../../demos/battlevision/README.md) and [Python tests](../../tests/test_battlevision.py).
