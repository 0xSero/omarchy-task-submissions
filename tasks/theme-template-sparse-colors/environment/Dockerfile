FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
# bin/omarchy-theme-set-templates and bin/omarchy-theme-color are the stock
# scripts from omacom/omarchy at 410b1be8f6c8629a1b5541f8f3d334b8a7c02997 (base of PR #19467).
RUN apt-get update && apt-get install -y --no-install-recommends gawk && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY bin/ /app/omarchy/bin/
COPY default/ /app/omarchy/default/
COPY stub-bin/ /usr/local/bin/
RUN chmod 0755 /app/omarchy/bin/* /usr/local/bin/* && \
    mkdir -p /home/demo/.local/state/omarchy/current/next-theme /home/demo/.config/omarchy/themed && \
    printf 'background = "#111111"\nforeground = "#eeeeee"\naccent = ""\nblue = "#336699"\nhyprland_active_border = ""\n' \
      >/home/demo/.local/state/omarchy/current/next-theme/colors.toml && \
    printf 'hypr={{ hypr_gradient hyprland_active_border blue }}\nshell={{ shell_gradient hyprland_active_border blue }}\nstart={{ gradient_start hyprland_active_border blue }}\n' \
      >/home/demo/.config/omarchy/themed/border.txt.tpl
ENV HOME=/home/demo OMARCHY_PATH=/app/omarchy PATH=/app/omarchy/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin
