#!/bin/bash
set -eu
cat > /app/preflight.py <<'PY'
MODULE = {"linux": "nvidia-open", "linux-omarchy": "linux-omarchy-nvidia-open"}


def resolve(rows, kernels, dkms):
    if dkms or not kernels:
        return []
    utils = next((r for r in rows if r["name"] == "nvidia-utils"), None)
    if not utils:
        return None
    pin = "nvidia-utils=" + utils["version"].rsplit("-", 1)[0]
    result = []
    for kernel, version in kernels.items():
        required = {pin, f"{kernel}={version}"}
        match = next((r for r in rows if r["name"] == MODULE[kernel]
                      and required.issubset(r["depends"])), None)
        if not match:
            return None
        result.append(f"{match['repo']}/{match['name']}")
    return result


def ready(rows, kernels, dkms=False):
    return resolve(rows, kernels, dkms) is not None
PY
cat > /app/transaction.py <<'PY'
from preflight import resolve


def targets(rows, kernels, dkms=False):
    return resolve(rows, kernels, dkms)
PY
