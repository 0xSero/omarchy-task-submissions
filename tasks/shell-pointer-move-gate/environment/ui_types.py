"""Lightweight geometry and menu entry types used by the Omarchy shell pickers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Point:
    x: float
    y: float


@dataclass
class Item:
    """Minimal Qt Quick Item model supporting nested coordinate mapping."""

    x: float = 0.0
    y: float = 0.0
    width: float = 0.0
    height: float = 0.0
    parent: Optional["Item"] = None

    def _root_offset(self) -> tuple[float, float]:
        ox, oy = 0.0, 0.0
        cur: Optional[Item] = self
        while cur is not None:
            ox += cur.x
            oy += cur.y
            cur = cur.parent
        return ox, oy

    def map_to_item(self, target: Optional["Item"], local_x: float, local_y: float) -> Point:
        if target is None or target is self:
            return Point(float(local_x), float(local_y))
        sx, sy = self._root_offset()
        tx, ty = target._root_offset()
        return Point(sx + float(local_x) - tx, sy + float(local_y) - ty)


@dataclass(frozen=True)
class MenuEntry:
    item_id: str
    label: str
    kind: str = "action"  # "action", "menu", or "link"
    target: Optional[str] = None
    action: Optional[str] = None
