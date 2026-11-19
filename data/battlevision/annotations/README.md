# BattleVision annotation guidance

This folder is reserved for a future labelled evaluation set. It intentionally contains no example predictions or fabricated results.

## Screenshot record

Store each permitted screenshot with a matching JSON record containing:

```json
{
  "image": "map_001.png",
  "map_id": "encounter_or_map_group",
  "width": 1920,
  "height": 1080,
  "grid": {
    "type": "square",
    "cell_size_pixels": 50,
    "feet_per_cell": 5,
    "origin": [100, 80]
  },
  "tokens": [
    {
      "id": "token_001",
      "category": "player",
      "center_x": 425,
      "center_y": 310,
      "radius": 24
    }
  ]
}
```

Replace these illustrative values with actual annotations; the example is a schema guide, not a measured sample. Record token centres in original screenshot pixels. Use `player`, `monster`, or `unknown`; do not infer a creature identity from artwork. Mark partially occluded or ambiguous tokens as unknown and note the ambiguity in a separate annotation note.

## Dataset hygiene and evaluation

- Obtain permission to store and use each screenshot; avoid including names or private table information.
- Keep screenshots from the same map/encounter in one dataset split to prevent near-duplicate leakage.
- Annotate all visible circular tokens, including difficult/partially occluded examples, using one consistent rule.
- Keep raw screenshots unchanged and store corrected copies separately.
- Report detection precision, recall, F1, false positives/negatives, centre error in pixels, and grid-cell assignment accuracy.
- Compare Hough and YOLO on the same held-out maps. Report dataset size and limitations with every result.

