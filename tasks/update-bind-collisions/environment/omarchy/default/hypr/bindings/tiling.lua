-- Window and workspace management.

o.bind("SUPER + W", "Close window", hl.dsp.window.close())
o.bind("SUPER + J", "Toggle window split", hl.dsp.layout("togglesplit"))
o.bind("SUPER + P", "Pseudo window", hl.dsp.window.pseudo())
o.bind("SUPER + T", "Toggle window floating/tiling", hl.dsp.window.float({ action = "toggle" }))
o.bind("SUPER + F", "Full screen", hl.dsp.window.fullscreen({ mode = "fullscreen" }))
o.bind("SUPER + ALT + F", "Full width", hl.dsp.window.fullscreen({ mode = "maximized" }))

for i = 1, 9 do
  o.bind("SUPER + code:" .. (9 + i), "Switch to workspace " .. i, hl.dsp.focus({ workspace = tostring(i) }))
  o.bind("SUPER + SHIFT + code:" .. (9 + i), "Move window to workspace " .. i, hl.dsp.window.move({ workspace = tostring(i) }))
end

o.bind("SUPER + TAB", "Next workspace", hl.dsp.focus({ workspace = "m+1" }))
o.bind("SUPER + SHIFT + TAB", "Previous workspace", hl.dsp.focus({ workspace = "m-1" }))

o.bind("SUPER + LEFT", "Move window focus left", hl.dsp.focus({ direction = "l" }))
o.bind("SUPER + RIGHT", "Move window focus right", hl.dsp.focus({ direction = "r" }))
o.bind("SUPER + UP", "Move window focus up", hl.dsp.focus({ direction = "u" }))
o.bind("SUPER + DOWN", "Move window focus down", hl.dsp.focus({ direction = "d" }))

-- Alt+Tab cycles and raises in one press: two actions on one key on purpose.
-- Going backwards lowers the window it leaves instead of raising the one it lands on.
o.bind("ALT + SHIFT + TAB", "Reveal active window on top", hl.dsp.window.alter_zorder({ mode = "bottom" }))
o.bind("ALT + TAB", "Focus on next window", hl.dsp.window.cycle_next())
o.bind("ALT + SHIFT + TAB", "Focus on previous window", hl.dsp.window.cycle_next({ next = false }))
o.bind("ALT + TAB", "Reveal active window on top", hl.dsp.window.bring_to_top())

o.bind("CTRL + ALT + TAB", "Focus on next monitor", hl.dsp.focus({ monitor = "+1" }))

-- Move and resize windows with the mouse.
o.bind("SUPER + mouse:272", "Move window", hl.dsp.window.drag(), { mouse = true })
o.bind("SUPER + mouse:273", "Resize window", hl.dsp.window.resize(), { mouse = true })
