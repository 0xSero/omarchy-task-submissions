FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
RUN apt-get update \
 && apt-get install -y --no-install-recommends lua5.4 \
 && rm -rf /var/lib/apt/lists/* \
 && useradd -m -s /bin/bash demo \
 && mkdir -p /app/bin /etc/modules-load.d /etc/systemd/system /var/lib/hwmon /var/log /home/demo/.config/hypr
COPY bin/hwmon-ctl /app/bin/hwmon-ctl
COPY bin/apply-fan-curve /app/bin/apply-fan-curve
COPY bin/coredumpctl /app/bin/coredumpctl
COPY config/fan-curve.json /etc/fan-curve.json
COPY config/chrome-flags.conf /home/demo/.config/chrome-flags.conf
COPY config/chromium-flags.conf /home/demo/.config/chromium-flags.conf
COPY config/hyprland.lua /home/demo/.config/hypr/hyprland.lua
COPY hwmon/amdgpu.json /var/lib/hwmon/amdgpu.json
COPY hwmon/nct6797.json /var/lib/hwmon/nct6797.json
COPY logs/ /var/log/
RUN chmod 0755 /app/bin/hwmon-ctl /app/bin/apply-fan-curve /app/bin/coredumpctl \
 && chmod 0644 /etc/fan-curve.json /var/lib/hwmon/amdgpu.json /var/lib/hwmon/nct6797.json /var/log/* \
 && chown -R demo:demo /home/demo \
 && chmod 0644 /home/demo/.config/chrome-flags.conf /home/demo/.config/chromium-flags.conf /home/demo/.config/hypr/hyprland.lua
WORKDIR /app
