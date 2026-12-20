-- Omarchy 4.5 Hyprland setup: defaults and optional update hooks.

local require_optional = require("default.hypr.require_optional")

require("default.hypr.autostart")
require("default.hypr.startup-cursor")
require("default.hypr.monitors")
require("default.hypr.envs")
require("default.hypr.looknfeel")
require_optional.module("default.hypr.post_update_hook")
