Plugging headphones into my laptop's 3.5 mm jack moves the sound, but the Omarchy bar, audio panel and volume popup still show speakers. Unplugging and plugging back in keeps the same output device listed the whole time.

Fix the headless Omarchy reproduction in `/app`. Run `/app/repro/demo` to see the switch without hardware. Keep the command and desktop entry points working.

- On startup and after a jack change, the bar and the output row should show the active route. On an output with a choice of ports, include the active port's description in its row alongside the device name, without repeating it if the name already includes it. Unplugging or switching to line-out should put the speaker icon back.
- The hardware volume keys should show the headphones icon when they adjust an audible headphone port. The keys can adjust a physical output behind the default effects sink, and may adjust a different output than the one the bar was last showing. Keep the mute and zero-volume icons, the volume value and the left/right balance. Ordinary notifications and brightness popups should look the same.
- Keep working with USB or Bluetooth devices that already identify as headphones and have no port data. A missing or unrecognized port must fall back to the device's own information. If audio restarts, do not keep showing a previously cached jack route while it is unavailable. When audio comes back, pick up the new route without reopening the panel.
- Keep external changes to the virtual microphone's volume and mute visible. Use one live audio event subscription for both inputs and outputs, even when there's no virtual microphone. Do not poll for routes while the system is idle. If another jack change arrives during a route read, the newest route should still appear.

Edit the application under `/app/bin` and `/app/shell`. Leave the reproduction adapters under `/app/repro` in place.
