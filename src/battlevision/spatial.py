"""Pixel-to-grid mapping, distance rules, and token-pair analysis."""

from __future__ import annotations

import math

from src.battlevision.models import GridCalibration, TokenDetection


DISTANCE_RULES = {
    "5e standard (diagonals cost 5 ft)": "chebyshev",
    "5-10-5 variant": "five_ten_five",
    "Euclidean": "euclidean",
}


def pixel_to_grid(x: float, y: float, grid: GridCalibration) -> tuple[int, int]:
    if grid.cell_size_pixels <= 0:
        raise ValueError("Grid cell size must be positive")
    return (
        math.floor((x - grid.origin_x) / grid.cell_size_pixels),
        math.floor((y - grid.origin_y) / grid.cell_size_pixels),
    )


def distance_in_cells(
    first: tuple[int, int], second: tuple[int, int], rule: str = "chebyshev"
) -> float:
    dx = abs(first[0] - second[0])
    dy = abs(first[1] - second[1])
    if rule == "chebyshev":
        return float(max(dx, dy))
    if rule == "five_ten_five":
        diagonal = min(dx, dy)
        straight = max(dx, dy) - diagonal
        return float(straight + diagonal + diagonal // 2)
    if rule == "euclidean":
        return math.hypot(dx, dy)
    raise ValueError(f"Unknown distance rule: {rule}")


def token_positions(
    detections: list[TokenDetection], grid: GridCalibration
) -> dict[str, tuple[int, int]]:
    return {
        detection.id: pixel_to_grid(detection.center_x, detection.center_y, grid)
        for detection in detections
        if detection.keep
    }


def distance_rows(
    detections: list[TokenDetection],
    grid: GridCalibration,
    rule: str = "chebyshev",
) -> list[dict]:
    positions = token_positions(detections, grid)
    by_id = {detection.id: detection for detection in detections if detection.keep}
    rows = []
    ids = list(positions)
    for index, first_id in enumerate(ids):
        for second_id in ids[index + 1 :]:
            first, second = positions[first_id], positions[second_id]
            cells = distance_in_cells(first, second, rule)
            rows.append(
                {
                    "From": f"{by_id[first_id].label} [{first_id[-4:]}]",
                    "To": f"{by_id[second_id].label} [{second_id[-4:]}]",
                    "Grid distance": cells,
                    "Feet": cells * grid.feet_per_cell,
                    "Adjacent": cells <= 1,
                }
            )
    return rows
