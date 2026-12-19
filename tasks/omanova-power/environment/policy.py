def rate(options, supplies):
    if any(s.get("status") == "Discharging" for s in supplies):
        return options.get("batteryRate", 5)
    return options.get("frameRate", 30)


def sleeping(output, monitors, previous):
    return any(not m.get("dpmsStatus") for m in monitors or [])
