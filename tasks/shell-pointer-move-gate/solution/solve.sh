#!/bin/bash
set -eu

cat > /app/pointer_move_gate.py <<'PY'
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
        self.initial_sample_allowed: bool = False
        self.last_x: float = 0.0
        self.last_y: float = 0.0

    def reset(self) -> None:
        self.primed = False
        self.initial_sample_allowed = False
        self.last_x = 0.0
        self.last_y = 0.0

    def allow_initial_sample(self) -> None:
        self.reset()
        self.initial_sample_allowed = True

    def moved(self, item: Optional[Item], mouse: Optional[Point]) -> bool:
        if item is None or mouse is None:
            self.reset()
            return False

        target = self.reference_item if self.reference_item is not None else item
        point = item.map_to_item(target, mouse.x, mouse.y)
        first_sample = not self.primed
        if not first_sample:
            did_move = (
                abs(point.x - self.last_x) > self.threshold
                or abs(point.y - self.last_y) > self.threshold
            )
        else:
            did_move = self.initial_sample_allowed

        # Keep the previous accepted position while filtering jitter so slow,
        # sub-threshold steps accumulate into deliberate pointer movement.
        if first_sample or did_move:
            self.last_x = point.x
            self.last_y = point.y
        self.primed = True
        self.initial_sample_allowed = False
        return did_move
PY

cat > /app/clipboard_picker.py <<'PY'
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
        self.filter_text = query
        self.scroll_y = 0.0
        self.selected_index = 0
        self.cursor_active = True
        self.disarm_pointer()
        self.rebuild_display()
        self.opened = True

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
        if not (0 <= index < len(self.rows)):
            return False
        return self.select_from_pointer(index, self.rows[index], Point(local_x, local_y))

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
PY

cat > /app/menu.py <<'PY'
"""Python mirror of Omarchy's shell/plugins/menu/Menu.qml pointer handoff."""

from __future__ import annotations

from typing import Callable, Mapping, Optional, Sequence

from pointer_move_gate import PointerMoveGate
from ui_types import Item, MenuEntry, Point


class Menu:
    def __init__(
        self,
        menus: Mapping[str, Sequence[MenuEntry]],
        *,
        root_id: str = "root",
        threshold: float = 1.0,
        row_height: float = 36.0,
        list_y: float = 48.0,
        on_surface_visible: Optional[Callable[["Menu"], None]] = None,
    ) -> None:
        self._menus: dict[str, list[MenuEntry]] = {k: list(v) for k, v in menus.items()}
        self.root_id: str = root_id
        self.row_height: float = float(row_height)
        self.list_y: float = float(list_y)
        self.scroll_y: float = 0.0
        self._on_surface_visible = on_surface_visible

        self.card = Item(x=0.0, y=0.0, width=420.0, height=380.0)
        self.list_container = Item(x=12.0, y=self.list_y, width=396.0, height=312.0, parent=self.card)
        self.pointer_gate = PointerMoveGate(reference_item=self.card, threshold=threshold)

        self._opened: bool = False
        self.active_menu: str = self.root_id
        self.nav_stack: list[str] = []
        self.filter_text: str = ""
        self.display_entries: list[MenuEntry] = []
        self.rows: list[Item] = []
        self.selected_index: int = 0
        self.cursor_active: bool = False
        self.applied_actions: list[tuple[str, Optional[str]]] = []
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

    def open(self, menu_id: Optional[str] = None) -> None:
        target = menu_id if menu_id in self._menus else self.root_id
        self.nav_stack = []
        self.active_menu = target
        self.filter_text = ""
        self.scroll_y = 0.0
        self.selected_index = 0
        self.cursor_active = True
        self.disarm_pointer()
        self.rebuild_display()
        self.opened = True

    def close(self) -> None:
        self.opened = False
        self.disarm_pointer()

    def rebuild_display(self) -> None:
        entries = self._menus.get(self.active_menu, [])
        needle = self.filter_text.strip().lower()
        if not needle:
            self.display_entries = list(entries)
        else:
            self.display_entries = [e for e in entries if needle in e.label.lower()]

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

    def set_active_menu(
        self,
        menu_id: str,
        push_history: bool = False,
        from_pointer: bool = False,
    ) -> None:
        if menu_id not in self._menus:
            menu_id = self.root_id
        if push_history and menu_id != self.active_menu:
            self.nav_stack = self.nav_stack + [self.active_menu]
        self.active_menu = menu_id
        self.filter_text = ""
        self.scroll_y = 0.0
        self.selected_index = 0
        self.cursor_active = True
        if from_pointer:
            self.pointer_gate.allow_initial_sample()
        else:
            self.disarm_pointer()
        self.rebuild_display()

    def go_back(self) -> bool:
        if not self.nav_stack:
            return False
        previous = self.nav_stack[-1]
        self.nav_stack = self.nav_stack[:-1]
        self.set_active_menu(previous, False, False)
        return True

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

    def apply_selected(self, item_id: str, action: Optional[str]) -> None:
        self.applied_actions.append((item_id, action))

    def activate_index(self, index: int, from_pointer: bool = False) -> bool:
        if not (0 <= index < len(self.display_entries)):
            return False
        row = self.display_entries[index]
        if row.kind in ("menu", "link"):
            self.set_active_menu(row.target or row.item_id, True, from_pointer)
        else:
            self.apply_selected(row.item_id, row.action)
        return True

    def activate_current(self) -> bool:
        return self.activate_index(self.selected_index, False)

    def select_from_pointer(self, index: int, row: Optional[Item], mouse: Optional[Point]) -> bool:
        if not self.opened or not (0 <= index < len(self.rows)):
            return False
        if not self.pointer_gate.moved(row, mouse):
            return False
        self.cursor_active = True
        self.selected_index = index
        return True

    def on_row_entered(self, index: int, local_x: float, local_y: float) -> bool:
        if not (0 <= index < len(self.rows)):
            return False
        return self.select_from_pointer(index, self.rows[index], Point(local_x, local_y))

    def on_row_position_changed(self, index: int, local_x: float, local_y: float) -> bool:
        if not (0 <= index < len(self.rows)):
            return False
        return self.select_from_pointer(index, self.rows[index], Point(local_x, local_y))

    def on_row_clicked(self, index: int) -> bool:
        if not self.opened or not (0 <= index < len(self.display_entries)):
            return False
        self.cursor_active = True
        self.selected_index = index
        return self.activate_index(index, True)
PY
