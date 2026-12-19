# demo.bar

My copy of the stock Omarchy bar (`omarchy.bar`, copied from Omarchy 4.0.4).
`shell.json` points `bar.id` at this folder, so the shell loads it instead of
the stock bar.

What I changed compared to stock:

- **Autohide / pin** (`/* demo-autohide */`): the bar parks off-screen and
  slides in on hover; `topbar-autohide.json` in `$XDG_RUNTIME_DIR` holds the
  pin state and the slide speed (`pinPinned`, `autohideHidden`, `barSlideMs`,
  `parked`, `parkMargin`).
- **Glassy background** (`/* demo-glassy */`) when `bar.background` is
  `"glassy"`.
- **Rich-text tooltips**: a tooltip that starts with `<html>` is rendered as
  rich text, so TopStats can stack CPU / RAM / NET on separate lines. The
  stock bar renders every tooltip as plain text.
- Center-section hover reveal for the indicators.

Keep these when touching the file.
