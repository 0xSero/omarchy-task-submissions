"""Parametric RL verifier for Omarchy shell PointerMoveGate, ClipboardPicker, and Menu."""

from __future__ import annotations

import math
import random
import sys

sys.path.insert(0, "/app")

from clipboard_picker import ClipboardPicker
from menu import Menu
from pointer_move_gate import PointerMoveGate
from ui_types import Item, MenuEntry, Point


def check_gate_core() -> None:
    card = Item(x=0.0, y=0.0, width=300.0, height=300.0)
    row = Item(x=10.0, y=20.0, width=280.0, height=32.0, parent=card)

    gate = PointerMoveGate(reference_item=card, threshold=1.0)
    assert gate.moved(row, Point(2.0, 3.0)) is False, "default initial sample must be ignored"
    assert gate.moved(row, Point(3.0, 4.0)) is False, "threshold-equal jitter must be ignored"
    assert gate.moved(row, Point(5.0, 4.0)) is True, "movement past threshold must be accepted"

    gate.reset()
    assert gate.moved(row, Point(7.0, 8.0)) is False, "reset must disarm initial sample"
    assert gate.moved(row, Point(7.6, 8.0)) is False, "first sub-threshold step accepted too early"
    assert gate.moved(row, Point(8.2, 8.0)) is True, "cumulative sub-threshold motion must pass"

    assert gate.moved(None, Point(100.0, 100.0)) is False
    assert gate.moved(row, None) is False
    assert gate.moved(row, Point(100.0, 100.0)) is False, "sample after null reset must re-prime"

    gate.reset()
    assert gate.moved(row, Point(20.0, 10.0)) is False
    row.y += 40.0
    assert gate.moved(row, Point(20.0, -30.0)) is False, (
        "delegate shift under stationary cursor must not count as pointer movement"
    )
    row.y -= 40.0


def check_gate_parametric_rl() -> None:
    rng = random.Random(6343)

    for trial in range(40):
        threshold = rng.choice([0.5, 1.0, 1.5, 2.0, 3.0])
        card = Item(x=rng.uniform(0, 50), y=rng.uniform(0, 50), width=500, height=500)
        row = Item(x=12.0, y=40.0, width=400.0, height=36.0, parent=card)
        gate = PointerMoveGate(reference_item=card, threshold=threshold)

        step = threshold * rng.choice([0.25, 0.4, 0.5, 0.75, 1.0])
        axis = rng.choice(["x", "y"])
        direction = rng.choice([-1.0, 1.0])
        x, y = rng.uniform(10.0, 80.0), rng.uniform(10.0, 80.0)
        assert gate.moved(row, Point(x, y)) is False
        anchor_x, anchor_y = x, y
        accepts = 0
        for _ in range(30):
            if axis == "x":
                x += direction * step
            else:
                y += direction * step
            expected = (
                abs(x - anchor_x) > threshold + 1e-12
                or abs(y - anchor_y) > threshold + 1e-12
            )
            got = gate.moved(row, Point(x, y))
            if abs(abs(x - anchor_x) - threshold) > 1e-9 and abs(abs(y - anchor_y) - threshold) > 1e-9:
                assert got is expected, (trial, threshold, step, (x, y), (anchor_x, anchor_y), got)
            if got:
                accepts += 1
                anchor_x, anchor_y = x, y
        expected_min_accepts = max(1, int(math.floor((30 * step) / (threshold * 2.0))))
        assert accepts >= expected_min_accepts, (trial, threshold, step, accepts)

        for _ in range(40):
            jx = anchor_x + rng.uniform(-threshold * 0.99, threshold * 0.99)
            jy = anchor_y + rng.uniform(-threshold * 0.99, threshold * 0.99)
            assert gate.moved(row, Point(jx, jy)) is False, (
                f"trial {trial}: jitter ({jx}, {jy}) near ({anchor_x}, {anchor_y}) passed T={threshold}"
            )


def check_clipboard_picker_scenarios() -> None:
    rng = random.Random(634301)

    entries = [f"Clip {i}" for i in range(8)]
    original = list(entries)

    def inject_stale_hover(picker: ClipboardPicker) -> None:
        picker.on_row_entered(4, 90.0, 12.0)

    picker = ClipboardPicker(entries, threshold=1.0, on_surface_visible=inject_stale_hover)
    picker.pointer_gate.primed = True
    picker.pointer_gate.last_x = 0.0
    picker.pointer_gate.last_y = 0.0
    picker.open()
    assert picker.selected_index == 0, (
        f"stale cursor stole clipboard selection on open: got {picker.selected_index}"
    )
    assert entries == original, "picker mutated caller input list"

    for threshold in (0.5, 1.0, 2.0):
        row_h = 32.0
        p = ClipboardPicker([f"Item {i}" for i in range(6)], threshold=threshold, row_height=row_h)
        p.open()
        assert p.on_row_position_changed(0, 50.0, row_h - 0.5) is False
        assert p.selected_index == 0
        step = threshold
        local_y = 0.5
        crossed = p.on_row_entered(1, 50.0, local_y)
        if not crossed:
            local_y += step
            crossed = p.on_row_position_changed(1, 50.0, local_y)
        assert crossed is True and p.selected_index == 1, (threshold, p.selected_index)

        assert p.on_row_entered(3, 50.0, 10.0) is True, (
            "contiguous row entry without follow-up motion must select"
        )
        assert p.selected_index == 3

        p.move_selection(-2)
        assert p.selected_index == 1
        card_y = p.rows[3].map_to_item(p.card, 50.0, 10.0).y
        assert p.on_row_entered(3, 50.0, 10.0) is False
        assert p.selected_index == 1
        p.set_scroll(2 * row_h)
        local_y_on_row5 = card_y - p.rows[5].map_to_item(p.card, 0.0, 0.0).y
        assert p.on_row_entered(5, 50.0, local_y_on_row5) is False, (
            "scrolling delegates under stationary cursor must not hijack keyboard selection"
        )
        assert p.selected_index == 1

    for trial in range(25):
        n = rng.randint(4, 12)
        threshold = rng.choice([0.5, 1.0, 1.5, 2.0])
        row_h = rng.choice([28.0, 36.0, 44.0])
        p = ClipboardPicker([f"Clip-{trial}-{i}" for i in range(n)], threshold=threshold, row_height=row_h)
        p.open()

        y_card = p.list_y + 4.0
        target_end = p.list_y + (n - 1) * row_h + row_h * 0.5
        prev_row = -1
        while y_card <= target_end:
            row_idx = min(n - 1, max(0, int((y_card - p.list_y) // row_h)))
            local_y = y_card - (p.list_y + row_idx * row_h)
            if row_idx != prev_row:
                p.on_row_entered(row_idx, 40.0, local_y)
                prev_row = row_idx
            else:
                p.on_row_position_changed(row_idx, 40.0, local_y)
            y_card += threshold
        assert p.selected_index == n - 1, (
            f"trial {trial}: slow flat sweep stuck at {p.selected_index}, expected {n - 1}"
        )

        p.set_filter(f"-{trial}-2")
        assert p.display_entries == [f"Clip-{trial}-2"]
        assert p.selected_index == 0
        assert p.activate_selected() == f"Clip-{trial}-2"


def check_menu_scenarios() -> None:
    rng = random.Random(634302)

    def make_menus(depth_rows: int) -> dict[str, list[MenuEntry]]:
        return {
            "root": [
                MenuEntry("apps", "Apps", "action", action="open-apps"),
                MenuEntry("style", "Style", "menu", target="style"),
                MenuEntry("setup", "Setup", "link", target="setup"),
                MenuEntry("system", "System", "menu", target="system"),
            ],
            "style": [
                MenuEntry(f"theme-{i}", f"Theme {i}", "action", action=f"theme-{i}")
                for i in range(depth_rows)
            ],
            "setup": [
                MenuEntry("audio", "Audio", "action", action="audio"),
                MenuEntry("display", "Display", "menu", target="display"),
                MenuEntry("network", "Network", "action", action="network"),
                MenuEntry("power", "Power", "action", action="power"),
            ],
            "display": [
                MenuEntry(f"disp-{i}", f"Display Opt {i}", "action", action=f"disp-{i}")
                for i in range(depth_rows)
            ],
            "system": [
                MenuEntry("lock", "Lock", "action", action="lock"),
                MenuEntry("reboot", "Reboot", "action", action="reboot"),
                MenuEntry("shutdown", "Shutdown", "action", action="shutdown"),
            ],
        }

    def inject_menu_stale_hover(m: Menu) -> None:
        m.on_row_entered(2, 80.0, 14.0)

    menu = Menu(make_menus(6), threshold=1.0, on_surface_visible=inject_menu_stale_hover)
    menu.pointer_gate.primed = True
    menu.pointer_gate.last_x = 0.0
    menu.pointer_gate.last_y = 0.0
    menu.open()
    assert menu.selected_index == 0, f"stale cursor hijacked Menu.open: {menu.selected_index}"

    for trial in range(30):
        depth_rows = rng.randint(4, 8)
        threshold = rng.choice([0.5, 1.0, 1.5, 2.0])
        m = Menu(make_menus(depth_rows), threshold=threshold)
        m.open()

        hover_row = rng.randint(1, depth_rows - 1)
        assert m.on_row_clicked(1) is True
        assert m.active_menu == "style"
        assert m.selected_index == 0
        assert m.on_row_entered(hover_row, 60.0, 12.0) is True, (
            f"trial {trial}: pointer-opened submenu ignored stationary cursor over row {hover_row}"
        )
        assert m.selected_index == hover_row

        other_row = (hover_row + 1) % depth_rows
        m.move_selection(1)
        kb_row = m.selected_index
        assert m.on_row_position_changed(hover_row, 60.0, 12.0) is False, (
            "keyboard move after pointer-opened submenu must stay disarmed"
        )
        assert m.selected_index == kb_row

        assert m.go_back() is True
        assert m.active_menu == "root"
        assert m.on_row_entered(3, 60.0, 12.0) is False
        assert m.selected_index == 0

        m.move_selection(2)
        assert m.activate_current() is True
        assert m.active_menu == "setup"
        assert m.selected_index == 0
        assert m.on_row_entered(2, 70.0, 15.0) is False, (
            f"trial {trial}: keyboard-opened submenu accepted stale cursor"
        )
        assert m.selected_index == 0

        steps = 0
        x = 70.0
        while m.selected_index != 2 and steps < 10:
            x += threshold * 0.6
            m.on_row_position_changed(2, x, 15.0)
            steps += 1
        assert m.selected_index == 2, f"trial {trial}: slow move after keyboard submenu open failed"

        assert m.on_row_clicked(1) is True
        assert m.active_menu == "display"
        m.move_selection(1)
        assert m.selected_index == 1
        assert m.on_row_entered(depth_rows - 1, 80.0, 10.0) is False, (
            "keyboard move before initial hover must cancel pointer-open one-shot allowance"
        )
        assert m.selected_index == 1

        assert m.on_row_clicked(other_row) is True
        assert m.applied_actions[-1] == (f"disp-{other_row}", f"disp-{other_row}")

        m.go_back()
        assert m.on_row_clicked(1) is True
        assert m.active_menu == "display"
        assert m.on_row_entered(2, 90.0, 10.0) is True
        assert m.selected_index == 2
        card_pt = m.rows[2].map_to_item(m.card, 90.0, 10.0)
        m.set_scroll(m.row_height)
        local_on_row3 = card_pt.y - m.rows[3].map_to_item(m.card, 0.0, 0.0).y
        assert m.on_row_entered(3, 90.0, local_on_row3) is False, (
            "one-shot initial sample exception was not consumed after first sample"
        )
        assert m.selected_index == 2


def main() -> None:
    check_gate_core()
    check_gate_parametric_rl()
    check_clipboard_picker_scenarios()
    check_menu_scenarios()
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
