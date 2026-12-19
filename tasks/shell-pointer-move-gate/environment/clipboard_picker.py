"""Python mirror of Omarchy's shell/plugins/clipboard/Clipboard.qml pointer selection."""

from __future__ import annotations

from typing import Callable, Optional, Sequence

from pointer_move_gate import PointerMoveGate
from ui_types import Item, Point


class ClipboardPicker:
    def __init__(
        self,
        entries: Sequence[str],
        *,
        threshold: float = 1.0,
        row_height: float = 36.0,
        list_y: float = 56.0,
        on_surface_visible: Optional[Callable[["ClipboardPicker"], None]] = None,
    ) -> None:
        self._all_entries: list[str] = list(entries)
        self.row_height: float = float(row_height)
        self.list_y: float = float(list_y)
        self.scroll_y: float = 0.0
        self._on_surface_visible = on_surface_visible

        self.card = Item(x=0.0, y=0.0, width=480.0, height=400.0)
        self.list_container = Item(x=12.0, y=self.list_y, width=456.0, height=320.0, parent=self.card)
        self.pointer_gate = PointerMoveGate(reference_item=self.card, threshold=threshold)

        self._opened: bool = False
        self.filter_text: str = ""
        self.display_entries: list[str] = []
        self.rows: list[Item] = []
        self.selected_index: int = 0
        self.cursor_active: bool = False
        self.pasted: list[str] = []
        self.rebuild_display()

    @property
    def opened(self) -> bool:
        return self._opened

    @opened.setter
    def opened(self, value: bool) -> None:
        became_visible = bool(value) and not self._opened
        self._opened = bool(value)
        if became_visible and self._on_surface_visible is not None:
            self._on_surface_visible(self)

    def disarm_pointer(self) -> None:
        self.pointer_gate.reset()

    def open(self, query: str = "") -> None:
        self.opened = True
        self.filter_text = query
        self.selected_index = 0
        self.cursor_active = True
        self.disarm_pointer()
        self.rebuild_display()

    def close(self) -> None:
        self.opened = False
        self.disarm_pointer()

    def rebuild_display(self) -> None:
        needle = self.filter_text.strip().lower()
        if not needle:
            self.display_entries = list(self._all_entries)
        else:
            self.display_entries = [e for e in self._all_entries if needle in e.lower()]

        self.rows = [
            Item(
                x=0.0,
                y=i * self.row_height - self.scroll_y,
                width=self.list_container.width,
                height=self.row_height,
                parent=self.list_container,
            )
            for i in range(len(self.display_entries))
        ]
        if not self.display_entries:
            self.selected_index = -1
        elif self.selected_index < 0 or self.selected_index >= len(self.display_entries):
            self.selected_index = 0

    def set_filter(self, query: str) -> None:
        self.filter_text = query
        self.selected_index = 0
        self.cursor_active = True
        self.disarm_pointer()
        self.rebuild_display()

    def set_scroll(self, scroll_y: float) -> None:
        self.scroll_y = float(scroll_y)
        self.rebuild_display()

    def move_selection(self, delta: int) -> None:
        if not self.display_entries:
            return
        self.disarm_pointer()
        self.cursor_active = True
        self.selected_index = (self.selected_index + delta) % len(self.display_entries)

    def activate_selected(self) -> Optional[str]:
        if 0 <= self.selected_index < len(self.display_entries):
            chosen = self.display_entries[self.selected_index]
            self.pasted.append(chosen)
            return chosen
        return None

    def select_from_pointer(self, index: int, row: Optional[Item], mouse: Optional[Point]) -> bool:
        if not self.opened or not (0 <= index < len(self.rows)):
            return False
        if not self.pointer_gate.moved(row, mouse):
            return False
        self.cursor_active = True
        self.selected_index = index
        return True

    def on_row_entered(self, index: int, local_x: float, local_y: float) -> bool:
        return False

    def on_row_position_changed(self, index: int, local_x: float, local_y: float) -> bool:
        if not (0 <= index < len(self.rows)):
            return False
        return self.select_from_pointer(index, self.rows[index], Point(local_x, local_y))

    def on_row_clicked(self, index: int) -> Optional[str]:
        if not self.opened or not (0 <= index < len(self.display_entries)):
            return None
        self.cursor_active = True
        self.selected_index = index
        return self.activate_selected()
