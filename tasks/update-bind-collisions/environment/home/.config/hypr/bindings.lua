-- Keep only your personal keybinding overrides here. Add new bindings or
-- unbind defaults before replacing them.

-- See current bindings and descriptions:
--   omarchy menu keybindings --print

-- Change an existing binding by unbinding it first, then binding the key again.
-- hl.unbind("SUPER + SPACE")
-- o.bind("SUPER + SPACE", "Omarchy menu", "omarchy-menu toggle root")

-- Disable a default binding without replacing it.
-- hl.unbind("SUPER + SHIFT + B")

-- Swap SUPER+SPACE and SUPER+ALT+SPACE (defaults: menu, apps).
hl.unbind("SUPER + SPACE")
hl.unbind("SUPER + ALT + SPACE")
o.bind("SUPER + SPACE", "Apps menu", "omarchy-menu toggle apps")
o.bind("SUPER + ALT + SPACE", "Omarchy menu", "omarchy-menu toggle root")

-- Was the YouTube web app. SUPER+Y covers it.
hl.unbind("SUPER + SHIFT + Y")

-- Was Activity (btop). Quick notes scratchpad instead.
hl.unbind("SUPER + CTRL + T")
o.bind("SUPER + CTRL + T", "Notes scratchpad", os.getenv("HOME") .. "/.config/hypr/scripts/notes-scratchpad.sh")

local home = os.getenv("HOME") or ""

local function send_key(mods, key)
  return function()
    hl.dispatch(hl.dsp.send_key_state({ mods = mods, key = key, state = "down" }))
    hl.timer(function()
      hl.dispatch(hl.dsp.send_key_state({ mods = mods, key = key, state = "up" }))
    end, { timeout = 50, type = "oneshot" })
  end
end

local function rebind(keys, description, dispatcher, options)
  pcall(hl.unbind, keys)
  o.bind(keys, description, dispatcher, options)
end

-- Browsers get fake fullscreen (tabs stay), everything else real fullscreen.
function smart_fullscreen()
  local w = hl.get_active_window()
  if not w then
    return
  end
  local class = (w.class or ""):lower()
  if class:find("^chromium") or class:find("^brave") then
    hl.dispatch(hl.dsp.window.fullscreen_state({ internal = 2, client = 0, action = "set" }))
  else
    hl.dispatch(hl.dsp.window.fullscreen({ mode = "fullscreen" }))
  end
end

rebind("SUPER + W", "Close window (players to tray)", home .. "/.config/hypr/scripts/close-or-tray.sh")
rebind("SUPER + F", "Smart fullscreen", smart_fullscreen)
rebind("SUPER + O", "Obsidian", { launch = "obsidian", focus = "^obsidian$" })
rebind("SUPER + T", "Telegram", { launch = "flatpak run org.telegram.desktop", focus = "^org\\.telegram\\.desktop$" })
rebind("SUPER + L", "Lock", "omarchy-system-lock")
rebind("SUPER + SHIFT + B", "Bluetooth toggle", home .. "/.local/bin/bluetooth-toggle")
rebind("SUPER + SHIFT + M", "Ambient noise", home .. "/.config/hypr/scripts/noise-ctl.sh summon")
rebind("SUPER + CTRL + N", "Toggle nightlight (Kelvin)", home .. "/.config/hypr/scripts/toggle-nightlight.sh")
rebind("SUPER + B", "Brave", { launch = "brave --ozone-platform=wayland", focus = "^brave-browser$" })
rebind("SUPER + Y", "YouTube", home .. "/.config/hypr/scripts/youtube-ctl.sh summon")
rebind("SUPER + M", "Mail", { launch = "brave --app=https://mail.example.com/" })

o.bind("SUPER + Z", "btop", { tui = "btop" })
o.bind("SUPER + SHIFT + T", "Typora toggle", home .. "/.config/hypr/scripts/typora-toggle.sh")
rebind("SUPER + SHIFT + V", "VLC summon", home .. "/.config/hypr/scripts/vlc-summon.sh")
rebind("ALT + F11", "Maximize window", hl.dsp.window.fullscreen({ mode = "maximized" }))

-- Tmux in a fresh terminal.
hl.bind("SUPER + ALT + RETURN", hl.dsp.exec_cmd("omarchy-launch-terminal-tmux"), { description = "Tmux" })

rebind("SUPER + CTRL + RETURN", "Herdr (focus or open on ws 4)", home .. "/.config/hypr/scripts/herdr-focus.sh")

pcall(function()
  rebind("mouse:277", "Smart fullscreen", smart_fullscreen)
  rebind("f15", "Copy", send_key("CTRL", "C"))
  rebind("f16", "Paste", send_key("CTRL", "V"))
end)

-- Monochrome screen mode. SUPER+CTRL+N is nightlight next door.
rebind("SUPER + CTRL + M", "Toggle monochrome screen", home .. "/.local/bin/monochrome-toggle")

-- Super + double-click (left) on any window pops it out (omarchy-hyprland-window-pop).
-- Hyprland has no double-click bind: the first press arms a 350 ms window, a second
-- press inside it pops. non_consuming keeps Super+drag (move window) working.
local dblpop_armed = false
o.bind("SUPER + mouse:272", "Pop window (double-click)", function()
  if dblpop_armed then
    dblpop_armed = false
    hl.dispatch(hl.dsp.exec_cmd("omarchy-hyprland-window-pop"))
    return
  end
  dblpop_armed = true
  hl.timer(function() dblpop_armed = false end, { timeout = 350, type = "oneshot" })
end, { non_consuming = true })
