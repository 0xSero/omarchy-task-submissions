def notch(screen, panels, override):
    width = int(screen["width"] / screen["scale"])
    if isinstance(override, int) and 0 < override < width:
        start = (width - override) // 2
        return start, start + override

    if screen["internal"] and screen["edge"] == "top":
        for panel in panels:
            if panel["width"] == screen["width"] and panel["top"]:
                return ()
    return None
