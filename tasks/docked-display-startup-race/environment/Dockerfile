FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
COPY hypr /app/config/hypr
COPY sim /app/sim
COPY bin /app/bin
COPY lib /usr/local/lib/login-sim
COPY standins /usr/local/bin
RUN chmod 0555 /app/bin/* /usr/local/bin/hyprctl /usr/local/bin/notify-send /usr/local/bin/omarchy-* /usr/local/bin/session-app \
 && chmod 0755 /app/config/hypr/scripts/*.sh \
 && for app in waybar hypridle swayosd-server; do ln -s session-app "/usr/local/bin/$app"; done
