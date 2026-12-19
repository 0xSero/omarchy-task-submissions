FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ENV OMARCHY_PATH=/app \
    PATH=/app/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
WORKDIR /app
COPY OMARCHY-LICENSE /app/LICENSE
COPY default /app/default
COPY stand-in /app/stand-in
COPY bin /app/bin
RUN chmod 755 /app/bin/omarchy-tailscale-receive /app/bin/omarchy-stand-in \
 && chmod -R a+rX /app \
 && useradd --create-home --uid 1000 --shell /bin/bash tester \
 && cd /app/bin \
 && for name in tailscale omarchy-notification-send omarchy-i18n uwsm-app xdg-open gio dex exo-open kde-open \
      kioclient gtk-launch; do \
      ln -s omarchy-stand-in "$name"; \
    done
