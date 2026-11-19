"""Small confirmed-position adapter for the existing encounter API."""

from __future__ import annotations

from src.battlevision.models import GridCalibration, TokenDetection
from src.battlevision.spatial import pixel_to_grid


def confirmed_position_updates(
    detections: list[TokenDetection],
    matches: dict[str, str],
    grid: GridCalibration,
) -> list[dict]:
    """Build explicit map-position patches; no combat state is included."""
    by_id = {detection.id: detection for detection in detections if detection.keep}
    updates = []
    for detection_id, participant_id in matches.items():
        detection = by_id.get(detection_id)
        if detection is None or not participant_id:
            continue
        x, y = pixel_to_grid(detection.center_x, detection.center_y, grid)
        updates.append(
            {
                "participant_id": participant_id,
                "map_position": {
                    "x": x,
                    "y": y,
                    "feet_per_cell": grid.feet_per_cell,
                },
            }
        )
    return updates
