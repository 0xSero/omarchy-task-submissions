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
        self.selected_index = 0
        self.cursor_active = True
        self.opened = True
        self.disarm_pointer()
        self.rebuild_display()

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

    def set_active_menu(self, menu_id: str, push_history: bool = False) -> None:
        if menu_id not in self._menus:
            menu_id = self.root_id
        if push_history and menu_id != self.active_menu:
            self.nav_stack = self.nav_stack + [self.active_menu]
        self.active_menu = menu_id
        self.filter_text = ""
        self.scroll_y = 0.0
        self.selected_index = 0
        self.cursor_active = True
        self.disarm_pointer()
        self.rebuild_display()

    def go_back(self) -> bool:
        if not self.nav_stack:
            return False
        previous = self.nav_stack[-1]
        self.nav_stack = self.nav_stack[:-1]
        self.set_active_menu(previous, False)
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

    def activate_index(self, index: int) -> bool:
        if not (0 <= index < len(self.display_entries)):
            return False
        row = self.display_entries[index]
        if row.kind in ("menu", "link"):
            self.set_active_menu(row.target or row.item_id, True)
        else:
            self.apply_selected(row.item_id, row.action)
        return True

    def activate_current(self) -> bool:
        return self.activate_index(self.selected_index)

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

    def on_row_clicked(self, index: int) -> bool:
        if not self.opened or not (0 <= index < len(self.display_entries)):
            return False
        self.cursor_active = True
        self.selected_index = index
        return self.activate_index(index)
