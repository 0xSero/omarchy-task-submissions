FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
RUN mkdir -p /app/default/libalpm/hooks /app/migrations
COPY --chmod=0755 bin/omarchy-hibernation-available bin/omarchy-hibernation-setup bin/omarchy-hibernation-remove /app/bin/
COPY --chmod=0755 default/systemd/system-sleep/keyboard-backlight /app/default/systemd/system-sleep/keyboard-backlight
