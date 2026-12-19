def select(event):
    for route in sorted(event["routes"], key=lambda r: r["metric"]):
        if route["dst"] == "default":
            return route["dev"], event["clients"]
    return None, []
