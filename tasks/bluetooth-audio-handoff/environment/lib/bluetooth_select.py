"""Selection and retry helpers modeled on omarchy-bluetooth-audio Model.js and Panel.qml."""

from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence


def _normalize_mac(value: Optional[str]) -> str:
    if not value:
        return ""
    cleaned = value.strip().upper().replace("-", ":").replace("_", ":")
    return cleaned


def resolve_device_action(
    rows: Sequence[Mapping[str, Any]],
    selected_object_path: str,
    action: str,
) -> Optional[dict[str, Any]]:
    """Resolve the device row for a queued row or confirmation-dialog action."""
    if not selected_object_path:
        return None
    # Bug: derives the MAC address from the path and picks the first row matching that MAC.
    tail = selected_object_path.rsplit("/", 1)[-1]
    address = tail[4:].replace("_", ":").upper() if tail.startswith("dev_") else ""
    for row in rows:
        if _normalize_mac(row.get("address")) == address:
            return {
                "action": action,
                "object_path": row["object_path"],
                "adapter": row.get("adapter") or row["object_path"].rsplit("/dev_", 1)[0],
                "address": row["address"],
            }
    return None


def _match_node(device: Mapping[str, Any], nodes: Sequence[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
    target_name = (device.get("name") or "").strip().lower()
    target_mac = _normalize_mac(device.get("address"))
    mac_underscore = target_mac.replace(":", "_")

    for node in nodes:
        desc = (node.get("description") or "").strip().lower()
        node_mac = _normalize_mac(node.get("mac"))
        node_name = (node.get("name") or "").upper()
        # Bug: accepts a display-name match on the first node even when it is ALSA/USB.
        if target_name and desc == target_name:
            return dict(node)
        if target_mac and (node_mac == target_mac or (mac_underscore and mac_underscore in node_name)):
            return dict(node)
    return None


def select_audio_endpoints(
    device: Mapping[str, Any],
    sinks: Sequence[Mapping[str, Any]],
    sources: Sequence[Mapping[str, Any]],
) -> dict[str, Optional[dict[str, Any]]]:
    """Select the Bluetooth PipeWire output sink and input source for a device."""
    return {
        "sink": _match_node(device, sinks),
        "source": _match_node(device, sources),
    }


def choose_retry_action(device: Mapping[str, Any], auth_failed: bool = False) -> str:
    """Decide whether Retry should run 'connect' or 'pair'."""
    # Bug: treats Trusted=true as sufficient to retry Connect even without a saved bond.
    if device.get("paired") or device.get("trusted"):
        return "connect"
    return "pair"
