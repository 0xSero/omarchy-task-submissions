FROM python:3.12-slim-bookworm

RUN apt-get update \
  && apt-get install -y --no-install-recommends bash jq lua5.4 \
  && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY bin/omarchy-hyprland-monitor-modeless /app/bin/omarchy-hyprland-monitor-modeless
COPY default/hypr/monitor-workspaces.lua /app/default/hypr/monitor-workspaces.lua
COPY default/hypr/paths.lua /app/default/hypr/paths.lua

RUN chmod +x /app/bin/omarchy-hyprland-monitor-modeless
