-- Menus, system and utilities.

o.bind("SUPER + SPACE", "Omarchy menu", { menu = "root" })
o.bind("SUPER + ALT + SPACE", "Apps menu", { menu = "apps" })
o.bind("SUPER + ESCAPE", "System menu", { menu = "system" })
o.bind("SUPER + K", "Show key bindings", "omarchy-menu-keybindings")
o.bind("SUPER + CTRL + T", "Theme menu", { menu = "theme" })
o.bind("SUPER + CTRL + L", "Lock system", "omarchy-system-lock")
o.bind("SUPER + SHIFT + SPACE", "Toggle top bar", "omarchy-toggle-bar")
o.bind("SUPER + CTRL + N", "Toggle nightlight", "omarchy-toggle-nightlight")
o.bind("SUPER + COMMA", "Dismiss last notification", "makoctl dismiss")
o.bind("PRINT", "Screenshot", "omarchy-capture-screenshot")
o.bind("SUPER + CTRL + ALT + E", "World clock", { panel = "omarchy.elsewhen" })

-- System monitor.
o.bind("SUPER + SHIFT + T", "Activity", { tui = "btop" })
