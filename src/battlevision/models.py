"""Shared data structures for detector output and manual review."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal


Category = Literal["player", "monster", "unknown"]


@dataclass
class TokenDetection:
    id: str
    label: str
    category: Category
    center_x: int
    center_y: int
    radius: int
    confidence: float | None = None
    keep: bool = True

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class GridCalibration:
    cell_size_pixels: float
    origin_x: float = 0
    origin_y: float = 0
    feet_per_cell: float = 5
