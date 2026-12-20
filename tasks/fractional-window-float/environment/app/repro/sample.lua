local panel = {
  width = 1920, height = 1080, scale = 1.3333333730697632,
  reserved = { top = 26 },
}
return {
  windows = {
    { name = "left", monitor = panel, at = { x = 0, y = 26 }, size = { x = 720, y = 784 } },
    { name = "right", monitor = panel, at = { x = 720, y = 26 }, size = { x = 720, y = 784 } },
  },
}
