"""Experimental grid-cell terrain segmentation and line-of-sight helpers."""

from __future__ import annotations

import math

import cv2
import numpy as np

from src.battlevision.models import GridCalibration


def analyze_terrain(
    image: np.ndarray,
    grid: GridCalibration,
    cluster_count: int = 4,
    inset_fraction: float = 0.12,
) -> tuple[list[dict], dict[int, tuple[int, int]]]:
    """Cluster calibrated cells by average Lab color and edge density.

    Returns cell records and representative RGB colors for rendering. The cell
    crop skips its outer edge to reduce the effect of visible grid lines.
    """
    if grid.cell_size_pixels <= 0:
        raise ValueError("Grid cell size must be positive")
    if cluster_count < 2 or cluster_count > 8:
        raise ValueError("Cluster count must be between 2 and 8")

    height, width = image.shape[:2]
    cell_size = float(grid.cell_size_pixels)
    min_x = math.floor((0 - grid.origin_x) / cell_size)
    max_x = math.floor((width - 1 - grid.origin_x) / cell_size)
    min_y = math.floor((0 - grid.origin_y) / cell_size)
    max_y = math.floor((height - 1 - grid.origin_y) / cell_size)
    estimated_cells = (max_x - min_x + 1) * (max_y - min_y + 1)
    if estimated_cells > 50_000:
        raise ValueError(
            "Owlbear's image grid is unusually fine for terrain analysis "
            "(over 50,000 cells). Check the map's grid alignment."
        )
    features: list[list[float]] = []
    cell_positions: list[tuple[int, int]] = []

    for cell_y in range(min_y, max_y + 1):
        for cell_x in range(min_x, max_x + 1):
            x0 = max(0, int(round(grid.origin_x + cell_x * cell_size)))
            y0 = max(0, int(round(grid.origin_y + cell_y * cell_size)))
            x1 = min(width, int(round(grid.origin_x + (cell_x + 1) * cell_size)))
            y1 = min(height, int(round(grid.origin_y + (cell_y + 1) * cell_size)))
            inset_x = int((x1 - x0) * inset_fraction)
            inset_y = int((y1 - y0) * inset_fraction)
            crop = image[y0 + inset_y : y1 - inset_y, x0 + inset_x : x1 - inset_x]
            if crop.shape[0] < 3 or crop.shape[1] < 3:
                continue

            lab = cv2.cvtColor(crop, cv2.COLOR_RGB2LAB)
            gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
            edges = cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0), 60, 140)
            edge_density = float(np.count_nonzero(edges)) / float(edges.size)
            mean_lab = np.mean(lab, axis=(0, 1), dtype=np.float32)
            features.append(
                [float(mean_lab[0]), float(mean_lab[1]), float(mean_lab[2]), edge_density * 35.0]
            )
            cell_positions.append((cell_x, cell_y))

    if not features:
        return [], {}
    actual_clusters = min(cluster_count, len(features))
    samples = np.asarray(features, dtype=np.float32)
    _compactness, labels, centers = cv2.kmeans(
        samples,
        actual_clusters,
        None,
        (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.5),
        3,
        cv2.KMEANS_PP_CENTERS,
    )
    palette: dict[int, tuple[int, int, int]] = {}
    for cluster_id, center in enumerate(centers):
        lab_color = np.array([[[center[0], center[1], center[2]]]], dtype=np.uint8)
        rgb = cv2.cvtColor(lab_color, cv2.COLOR_LAB2RGB)[0, 0]
        palette[cluster_id] = tuple(int(value) for value in rgb)

    cells = [
        {
            "x": position[0],
            "y": position[1],
            "cluster": int(labels[index, 0]),
            "edge_density": round(features[index][3] / 35.0, 3),
        }
        for index, position in enumerate(cell_positions)
    ]
    return cells, palette


def render_terrain_overlay(
    image: np.ndarray,
    grid: GridCalibration,
    cells: list[dict],
    palette: dict[int, tuple[int, int, int]],
) -> np.ndarray:
    """Tint each analyzed cell by its cluster, preserving the screenshot below."""
    overlay = image.copy()
    height, width = image.shape[:2]
    size = float(grid.cell_size_pixels)
    for cell in cells:
        x0 = max(0, int(round(grid.origin_x + cell["x"] * size)))
        y0 = max(0, int(round(grid.origin_y + cell["y"] * size)))
        x1 = min(width, int(round(grid.origin_x + (cell["x"] + 1) * size)))
        y1 = min(height, int(round(grid.origin_y + (cell["y"] + 1) * size)))
        color = np.asarray(palette[cell["cluster"]], dtype=np.float32)
        overlay[y0:y1, x0:x1] = (
            overlay[y0:y1, x0:x1].astype(np.float32) * 0.55 + color * 0.45
        ).astype(np.uint8)
    return render_grid(overlay, grid)


def suggested_blocked_cells(cells: list[dict]) -> tuple[set[tuple[int, int]], float]:
    """Suggest textured cells without asking the user to select cluster IDs.

    This is a deliberately cautious visual heuristic, not semantic terrain
    recognition. It ranks cells by edge density and flags the upper fifth.
    """
    if not cells:
        return set(), 0.0
    edge_values = np.asarray([cell["edge_density"] for cell in cells], dtype=np.float32)
    threshold = max(0.08, float(np.quantile(edge_values, 0.80)))
    candidates = {
        (cell["x"], cell["y"])
        for cell in cells
        if cell["edge_density"] >= threshold
    }
    return candidates, threshold


def render_blocked_overlay(
    image: np.ndarray,
    grid: GridCalibration,
    blocked_cells: set[tuple[int, int]],
) -> np.ndarray:
    """Tint automatically suggested obstruction cells red over the map."""
    height, width = image.shape[:2]
    overlay = image.copy()
    size = float(grid.cell_size_pixels)
    red = np.asarray([240, 48, 58], dtype=np.float32)
    for cell_x, cell_y in blocked_cells:
        x0 = max(0, int(round(grid.origin_x + cell_x * size)))
        y0 = max(0, int(round(grid.origin_y + cell_y * size)))
        x1 = min(width, int(round(grid.origin_x + (cell_x + 1) * size)))
        y1 = min(height, int(round(grid.origin_y + (cell_y + 1) * size)))
        if x1 <= x0 or y1 <= y0:
            continue
        overlay[y0:y1, x0:x1] = (
            overlay[y0:y1, x0:x1].astype(np.float32) * 0.5 + red * 0.5
        ).astype(np.uint8)
    return render_grid(overlay, grid)


def render_grid(image: np.ndarray, grid: GridCalibration) -> np.ndarray:
    """Draw the calibrated square grid over an RGB image."""
    height, width = image.shape[:2]
    base = cv2.cvtColor(image.copy(), cv2.COLOR_RGB2BGR)
    overlay = base.copy()
    step = max(1, int(round(grid.cell_size_pixels)))
    first_x = int(grid.origin_x % step)
    first_y = int(grid.origin_y % step)
    color = (120, 190, 140)
    for x in range(first_x, width, step):
        cv2.line(overlay, (x, 0), (x, height), color, 1, cv2.LINE_AA)
    for y in range(first_y, height, step):
        cv2.line(overlay, (0, y), (width, y), color, 1, cv2.LINE_AA)
    return cv2.cvtColor(cv2.addWeighted(overlay, 0.35, base, 0.65, 0), cv2.COLOR_BGR2RGB)


def cells_crossed(
    start: tuple[int, int], end: tuple[int, int], blocked: set[tuple[int, int]]
) -> list[tuple[int, int]]:
    """Return blocked intermediate cells along a Bresenham grid line."""
    x0, y0 = start
    x1, y1 = end
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    error = dx - dy
    found = []
    while (x0, y0) != (x1, y1):
        twice_error = 2 * error
        if twice_error > -dy:
            error -= dy
            x0 += sx
        if twice_error < dx:
            error += dx
            y0 += sy
        if (x0, y0) != end and (x0, y0) != start and (x0, y0) in blocked:
            found.append((x0, y0))
    return found


def segments_intersect(
    first_start: tuple[float, float],
    first_end: tuple[float, float],
    second_start: tuple[float, float],
    second_end: tuple[float, float],
) -> bool:
    """Return whether two closed line segments intersect in map pixels."""
    def orientation(a, b, c) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def on_segment(a, b, p) -> bool:
        return (
            min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])
        )

    a, b, c, d = first_start, first_end, second_start, second_end
    o1, o2 = orientation(a, b, c), orientation(a, b, d)
    o3, o4 = orientation(c, d, a), orientation(c, d, b)
    if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and (
        (o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)
    ):
        return True
    epsilon = 1e-6
    return (
        (abs(o1) <= epsilon and on_segment(a, b, c))
        or (abs(o2) <= epsilon and on_segment(a, b, d))
        or (abs(o3) <= epsilon and on_segment(c, d, a))
        or (abs(o4) <= epsilon and on_segment(c, d, b))
    )
