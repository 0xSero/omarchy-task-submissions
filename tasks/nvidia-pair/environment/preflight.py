MODULE = {"linux": "nvidia-open", "linux-omarchy": "linux-omarchy-nvidia-open"}


def ready(rows, kernels, dkms=False):
    if dkms or not kernels:
        return True
    utils = next((r for r in rows if r["name"] == "nvidia-utils"), None)
    if not utils:
        return False
    pin = "nvidia-utils=" + utils["version"].split("-")[0]
    for kernel in kernels:
        first = next((r for r in rows if r["name"] == MODULE[kernel]), None)
        if not first or pin not in first["depends"]:
            return False
    return True
