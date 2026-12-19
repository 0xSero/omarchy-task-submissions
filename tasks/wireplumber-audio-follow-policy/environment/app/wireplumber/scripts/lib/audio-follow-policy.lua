-- Settings for the Omarchy default-microphone follower.
-- Read by audio-follow.lua through require("audio-follow-policy").

return {
  -- Select the microphone that belongs to the default output.
  -- false hands the choice back to stock WirePlumber.
  follow_output = true,

  -- Bluetooth outputs prefer the Pods 64 kHz microphone, never BlueZ HFP.
  -- "none" keeps both Pods and BlueZ microphones out.
  bluetooth_mic = "pods",

  -- Unmute a microphone when it becomes the default after startup.
  -- A later manual mute stays muted, and volume is never changed.
  unmute_on_switch = true,

  -- A microphone picked by the user holds for that output until the
  -- output changes or the configured pick is cleared.
  sticky_manual_override = true,

  -- Tie-breaks between inputs on the same device, best first.
  -- Matched case-insensitively against node.name.
  preferred_source_tokens = { "mono-fallback", "input", "mic" },
}
