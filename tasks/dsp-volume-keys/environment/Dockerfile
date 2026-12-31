FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        pipewire-bin pipewire-pulse wireplumber pulseaudio-utils dbus-daemon \
    && rm -rf /var/lib/apt/lists/*
# No Bluetooth controller or systemd seat manager inside Harbor.
RUN mkdir -p /etc/wireplumber && sed '/name = bluetooth.lua/d' \
    /usr/share/wireplumber/wireplumber.conf > /etc/wireplumber/wireplumber.conf
WORKDIR /app
ENV LC_ALL=C
COPY desk.py example.py sink.py keys.py ./
