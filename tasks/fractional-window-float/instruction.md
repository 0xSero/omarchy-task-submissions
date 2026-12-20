When I switch a populated Omarchy workspace from tiling to Floating, windows that were side by side can jump into the middle. On my fractionally scaled monitor this includes tiles that were completely visible and flush with the bottom or right edge. The public demo exercises the layout action without starting a compositor.

Keep wholly visible tiles that share a screen in their original arrangement, with the usual spacing and clearance for a titlebar when that plugin is present. Use the original positions even when taking one window out of tiling immediately rearranges other tiles or floats its group. Handle rotated and offset outputs as well as the laptop panel. An offscreen tile or a window that had the screen to itself should still get the normal centered cascade and stay clear of the bar.

Switching back should retile the windows the mode took out of tiling. Leave independently floating dialogs, pinned windows and fullscreen windows alone. Reloading the layout should preserve the same distinction.

Fix the Omarchy workspace mode under `/app/default/hypr`. Leave the compositor adapter under `/app/repro` intact.
