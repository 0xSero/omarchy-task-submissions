#!/bin/bash
set -eu

cat > /app/bin/apply-fan-curve <<'PY'
#!/usr/local/bin/python3 -IPB
import json
import subprocess
import sys

HWMON_CTL = "/app/bin/hwmon-ctl"
DEFAULT_CURVE = "/etc/fan-curve.json"


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate_curve(cfg):
    if not isinstance(cfg, dict):
        raise ValueError("curve must be an object")
    points = cfg.get("points")
    if not isinstance(points, list) or len(points) != 5:
        raise ValueError("curve must contain 5 points")
    prev_temp = 0
    for point in points:
        if not isinstance(point, dict):
            raise ValueError("point must be an object")
        temp = point.get("temp")
        pwm = point.get("pwm")
        if not is_int(temp) or temp < 0 or temp > 120000:
            raise ValueError("temp out of range")
        if temp < prev_temp:
            raise ValueError("curve temperatures must be non-decreasing")
        if not is_int(pwm) or pwm < 0 or pwm > 255:
            raise ValueError("pwm out of range")
        prev_temp = temp
    for key in ("step_up_time", "step_down_time", "temp_tolerance"):
        val = cfg.get(key)
        if not is_int(val) or val < 0 or val > 60000:
            raise ValueError(f"{key} out of range")


def read_attr(attr):
    out = subprocess.check_output([HWMON_CTL, "read", "nct6797", attr], text=True)
    return int(out.strip(), 10)


def write_attr(attr, value):
    subprocess.run([HWMON_CTL, "write", "nct6797", attr, str(value)], check=True)


def main():
    if len(sys.argv) > 2:
        raise ValueError("usage: apply-fan-curve [curve.json]")
    curve_path = sys.argv[1] if len(sys.argv) == 2 else DEFAULT_CURVE
    with open(curve_path, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    validate_curve(cfg)
    points = cfg["points"]
    current = [read_attr(f"pwm2_auto_point{i}_temp") for i in range(1, 6)]
    targets = [p["temp"] for p in points]

    for i in range(5):
        if targets[i] < current[i]:
            write_attr(f"pwm2_auto_point{i + 1}_temp", targets[i])
            current[i] = targets[i]

    for i in range(4, -1, -1):
        if targets[i] > current[i]:
            write_attr(f"pwm2_auto_point{i + 1}_temp", targets[i])
            current[i] = targets[i]

    for i, point in enumerate(points, start=1):
        write_attr(f"pwm2_auto_point{i}_pwm", point["pwm"])

    write_attr("pwm2_step_up_time", cfg["step_up_time"])
    write_attr("pwm2_step_down_time", cfg["step_down_time"])
    write_attr("pwm2_temp_tolerance", cfg["temp_tolerance"])
    write_attr("pwm2_enable", 5)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, json.JSONDecodeError, subprocess.CalledProcessError) as exc:
        sys.stderr.write(f"{exc}\n")
        sys.exit(1)
PY
chmod 0755 /app/bin/apply-fan-curve

printf "nct6775\n" > /etc/modules-load.d/nct6775.conf
chmod 0644 /etc/modules-load.d/nct6775.conf

cat > /etc/systemd/system/fan-curve.service <<'UNIT'
[Unit]
Description=Apply quiet nct6797 fan curve
After=systemd-modules-load.service suspend.target hibernate.target hybrid-sleep.target

[Service]
Type=oneshot
ExecStart=/app/bin/apply-fan-curve /etc/fan-curve.json

[Install]
WantedBy=multi-user.target suspend.target hibernate.target hybrid-sleep.target
UNIT
chmod 0644 /etc/systemd/system/fan-curve.service

cat > /home/demo/.config/chrome-flags.conf <<'CONF'
--ozone-platform=x11
--enable-gpu-rasterization
--ignore-gpu-blocklist
CONF
chown demo:demo /home/demo/.config/chrome-flags.conf
chmod 0644 /home/demo/.config/chrome-flags.conf

cat > /home/demo/.config/chromium-flags.conf <<'CONF'
--ozone-platform=x11
--enable-gpu-rasterization
CONF
chown demo:demo /home/demo/.config/chromium-flags.conf
chmod 0644 /home/demo/.config/chromium-flags.conf

cat > /home/demo/.config/hypr/hyprland.lua <<'LUA'
local config = {
  monitor = ",preferred,auto,1",
  env = {
    XCURSOR_SIZE = "24",
    ELECTRON_OZONE_PLATFORM_HINT = "x11",
  },
  input = {
    kb_layout = "us",
    repeat_rate = 35,
    repeat_delay = 300,
  },
}

return config
LUA
chown demo:demo /home/demo/.config/hypr/hyprland.lua
chmod 0644 /home/demo/.config/hypr/hyprland.lua
