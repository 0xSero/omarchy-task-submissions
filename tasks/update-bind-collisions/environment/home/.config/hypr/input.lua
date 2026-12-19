-- Personal input overrides. Loaded after the Omarchy defaults.

local home = os.getenv("HOME") or ""

hl.config({
  input = {
    kb_layout = "us,de",
    kb_options = "compose:ralt,grp:alt_shift_toggle",
    repeat_rate = 40,
    repeat_delay = 600,
    sensitivity = 0.4,
    touchpad = {
      natural_scroll = true,
      scroll_factor = 0.4,
    },
  },
})

o.window("(Alacritty|kitty|foot)", { scroll_touchpad = 1.5 })

local function send_key(mods, key)
  return function()
    hl.dispatch(hl.dsp.send_key_state({ mods = mods, key = key, state = "down" }))
    hl.timer(function()
      hl.dispatch(hl.dsp.send_key_state({ mods = mods, key = key, state = "up" }))
    end, { timeout = 50, type = "oneshot" })
  end
end

pcall(function()
  hl.gesture({ fingers = 3, direction = "horizontal", action = "workspace" })
  -- Three fingers up: fullscreen the window under the cursor.
  hl.gesture({
    fingers = 3,
    direction = "up",
    action = function()
      if smart_fullscreen then
        smart_fullscreen()
      else
        hl.exec_cmd(home .. "/.config/hypr/scripts/smart-fullscreen.sh")
      end
    end,
  })
  -- Three fingers down: close it (or send it to the tray).
  hl.gesture({
    fingers = 3,
    direction = "down",
    action = function()
      hl.exec_cmd(home .. "/.config/hypr/scripts/smart-close.sh")
    end,
  })
  -- Browser back / forward.
  hl.gesture({ fingers = 2, direction = "right", action = send_key("ALT", "LEFT") })
  hl.gesture({ fingers = 2, direction = "left", action = send_key("ALT", "RIGHT") })
end)
