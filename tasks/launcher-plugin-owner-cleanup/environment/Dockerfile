FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
COPY lib/ lib/
COPY bin/ bin/
RUN chmod +x bin/*
COPY system.desktop /usr/local/share/applications/omarchy-demo.desktop
COPY system.desktop /usr/share/applications/omarchy-demo.desktop
COPY system.desktop /usr/share/applications/omarchy-viewer.desktop
COPY builtin /usr/share/omarchy/shell/plugins/omarchy.clock/bin/open
