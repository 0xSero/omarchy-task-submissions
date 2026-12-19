"""Python mirror of Omarchy's shell/Ui/PointerMoveGate.qml."""

from __future__ import annotations

from typing import Optional

from ui_types import Item, Point


class PointerMoveGate:
    """Filters synthetic hover churn from moving delegates under a stationary pointer."""

    def __init__(self, reference_item: Optional[Item] = None, threshold: float = 1.0) -> None:
        self.reference_item: Optional[Item] = reference_item
        self.threshold: float = float(threshold)
        self.primed: bool = False
        self.last_x: float = 0.0
        self.last_y: float = 0.0

    def reset(self) -> None:
        self.primed = False
        self.last_x = 0.0
        self.last_y = 0.0

    def moved(self, item: Optional[Item], mouse: Optional[Point]) -> bool:
        if item is None or mouse is None:
            self.reset()
            return False

        target = self.reference_item if self.reference_item is not None else item
        point = item.map_to_item(target, mouse.x, mouse.y)
        did_move = self.primed and (
            abs(point.x - self.last_x) > self.threshold
            or abs(point.y - self.last_y) > self.threshold
        )

        self.last_x = point.x
        self.last_y = point.y
        self.primed = True
        return did_move
