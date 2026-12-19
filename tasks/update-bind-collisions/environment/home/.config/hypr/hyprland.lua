-- Learn how to configure Hyprland: https://wiki.hypr.land/Configuring/

-- To skip every Omarchy default binding, uncomment before the require below:
-- omarchy_default_bindings = false
-- To skip Omarchy's default touchpad gestures:
-- omarchy_default_gestures = false

-- Omarchy defaults (helpers, bindings, gestures). Don't edit those files.
require("default.hypr.omarchy")

-- Personal overrides, loaded after the defaults.
require("hypr.input")
require("hypr.bindings")
