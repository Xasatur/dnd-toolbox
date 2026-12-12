"""Classical circular-token detector used for the BattleVision MVP."""

from __future__ import annotations

from abc import ABC, abstractmethod
from io import BytesIO

import cv2
import numpy as np
from PIL import Image, UnidentifiedImageError

from src.battlevision.models import TokenDetection
from src.battlevision.models import GridCalibration


class TokenDetector(ABC):
    @abstractmethod
    def detect(self, image: np.ndarray) -> list[TokenDetection]:
        """Return candidate token detections in source-image pixel coordinates."""


class HoughTokenDetector(TokenDetector):
    """Find approximately circular tokens with Gaussian blur and Hough circles."""

    def __init__(
        self,
        min_distance: int = 36,
        edge_threshold: int = 100,
        accumulator_threshold: int = 30,
        min_radius: int = 12,
        max_radius: int = 100,
    ) -> None:
        self.min_distance = min_distance
        self.edge_threshold = edge_threshold
        self.accumulator_threshold = accumulator_threshold
        self.min_radius = min_radius
        self.max_radius = max_radius

    def detect(self, image: np.ndarray) -> list[TokenDetection]:
        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("Expected an RGB image")
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        blurred = cv2.GaussianBlur(gray, (9, 9), 2)
        circles = cv2.HoughCircles(
            blurred,
            cv2.HOUGH_GRADIENT,
            dp=1.2,
            minDist=max(1, self.min_distance),
            param1=max(1, self.edge_threshold),
            param2=max(1, self.accumulator_threshold),
            minRadius=max(0, self.min_radius),
            maxRadius=max(0, self.max_radius),
        )
        if circles is None:
            return []
        rounded = np.uint16(np.around(circles[0]))
        ordered = sorted(rounded.tolist(), key=lambda circle: (circle[1], circle[0]))
        return [
            TokenDetection(
                id=f"detected_{index + 1:03d}",
                label=f"Token {index + 1}",
                category="unknown",
                center_x=int(x),
                center_y=int(y),
                radius=int(radius),
                confidence=None,
            )
            for index, (x, y, radius) in enumerate(ordered)
        ]


def load_screenshot(
    contents: bytes, filename: str, max_bytes: int = 10 * 1024 * 1024
) -> np.ndarray:
    """Validate and decode a PNG or JPEG without resizing the source."""
    suffix = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if suffix not in {"png", "jpg", "jpeg"}:
        raise ValueError("Upload a PNG or JPEG screenshot")
    if not contents or len(contents) > max_bytes:
        raise ValueError("Screenshot must be between 1 byte and 10 MB")
    try:
        with Image.open(BytesIO(contents)) as source:
            if source.format not in {"PNG", "JPEG"}:
                raise ValueError("Upload a PNG or JPEG screenshot")
            width, height = source.size
    except (UnidentifiedImageError, OSError) as error:
        raise ValueError(
            "The uploaded file could not be decoded as an image"
        ) from error
    if width < 64 or height < 64:
        raise ValueError("Screenshot dimensions must be at least 64 by 64 pixels")
    if width * height > 50_000_000:
        raise ValueError("Screenshot is too large to process (maximum 50 megapixels)")
    encoded = np.frombuffer(contents, dtype=np.uint8)
    image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("The uploaded file could not be decoded as an image")
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def render_overlay(image: np.ndarray, detections: list[TokenDetection]) -> np.ndarray:
    """Return an RGB copy with candidate circles, centres, and editable labels."""
    canvas = cv2.cvtColor(image.copy(), cv2.COLOR_RGB2BGR)
    colors = {
        "player": (255, 190, 70),
        "monster": (80, 100, 255),
        "unknown": (0, 210, 230),
    }
    for detection in detections:
        if not detection.keep:
            continue
        color = colors.get(detection.category, colors["unknown"])
        center = (int(detection.center_x), int(detection.center_y))
        cv2.circle(canvas, center, max(2, int(detection.radius)), color, 2, cv2.LINE_AA)
        cv2.circle(canvas, center, 3, color, -1, cv2.LINE_AA)
        text = f"{detection.label} ({detection.category})"
        cv2.putText(
            canvas,
            text,
            (center[0] + 8, center[1] - 8),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            color,
            2,
            cv2.LINE_AA,
        )
    return cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)


def render_grid(image: np.ndarray, grid: GridCalibration) -> np.ndarray:
    """Draw a light square-grid preview without changing source coordinates."""
    height, width = image.shape[:2]
    base = cv2.cvtColor(image.copy(), cv2.COLOR_RGB2BGR)
    overlay = base.copy()
    step = max(1, int(round(grid.cell_size_pixels)))
    color = (120, 190, 140)
    first_x = int(grid.origin_x % step)
    first_y = int(grid.origin_y % step)
    for x in range(first_x, width, step):
        cv2.line(overlay, (x, 0), (x, height), color, 1, cv2.LINE_AA)
    for y in range(first_y, height, step):
        cv2.line(overlay, (0, y), (width, y), color, 1, cv2.LINE_AA)
    return cv2.cvtColor(
        cv2.addWeighted(overlay, 0.28, base, 0.72, 0), cv2.COLOR_BGR2RGB
    )
