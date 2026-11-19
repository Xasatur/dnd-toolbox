from io import BytesIO

import pytest
from PIL import Image

from src.battlevision.adapter import confirmed_position_updates
from src.battlevision.detector import load_screenshot
from src.battlevision.models import GridCalibration, TokenDetection
from src.battlevision.spatial import distance_in_cells, pixel_to_grid


def test_pixel_to_grid_uses_calibrated_origin_and_crop_offsets():
    grid = GridCalibration(cell_size_pixels=50, origin_x=100, origin_y=80)

    assert pixel_to_grid(149, 129, grid) == (0, 0)
    assert pixel_to_grid(150, 130, grid) == (1, 1)
    assert pixel_to_grid(75, 80, grid) == (-1, 0)


def test_distance_rules_are_selectable_and_consistent():
    first = (1, 1)
    second = (4, 3)

    assert distance_in_cells(first, second, "chebyshev") == 3
    assert distance_in_cells(first, second, "five_ten_five") == 4
    assert round(distance_in_cells(first, second, "euclidean"), 3) == 3.606


def test_confirmed_position_adapter_only_updates_kept_matched_tokens():
    detections = [
        TokenDetection("d1", "Goblin", "monster", 210, 130, 20),
        TokenDetection("d2", "Unknown", "unknown", 300, 180, 18, keep=False),
    ]
    grid = GridCalibration(cell_size_pixels=50, origin_x=100, origin_y=80)

    result = confirmed_position_updates(
        detections,
        {"d1": "combatant-1", "d2": "combatant-2", "missing": "combatant-3"},
        grid,
    )

    assert result == [
        {
            "participant_id": "combatant-1",
            "map_position": {"x": 2, "y": 1, "feet_per_cell": 5},
        }
    ]


def test_screenshot_loader_keeps_original_size_and_rejects_wrong_content():
    encoded = BytesIO()
    Image.new("RGB", (100, 80), color="black").save(encoded, format="PNG")

    image = load_screenshot(encoded.getvalue(), "map.png")

    assert image.shape == (80, 100, 3)
    with pytest.raises(ValueError, match="could not be decoded"):
        load_screenshot(b"not an image", "map.png")
    with pytest.raises(ValueError, match="PNG or JPEG"):
        load_screenshot(encoded.getvalue(), "map.gif")
