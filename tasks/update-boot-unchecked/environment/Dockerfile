FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ENV OMARCHY_PATH=/app \
    OMARCHY_UPDATE_LOGGED=1 \
    PATH=/app/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
WORKDIR /app
COPY OMARCHY-LICENSE /app/LICENSE
COPY default /app/default
COPY bin /app/bin
RUN chmod 755 /app/bin/omarchy-update /app/bin/omarchy-stand-in \
 && cd /app/bin \
 && for name in sudo omarchy-done omarchy-hook omarchy-i18n omarchy-lifecycle-dispatch omarchy-migrate \
      omarchy-notification-dismiss omarchy-notification-send omarchy-restart-browser omarchy-restart-shell \
      omarchy-shell omarchy-snapshot omarchy-update-analyze-logs omarchy-update-apple-graphics \
      omarchy-update-aur-pkgs omarchy-update-boot omarchy-update-confirm omarchy-update-dev \
      omarchy-update-keyring omarchy-update-legacy-mac-check omarchy-update-lock omarchy-update-mise \
      omarchy-update-orphan-pkgs omarchy-update-pkg-prune omarchy-update-requires-free-space \
      omarchy-update-restart omarchy-update-stay-awake omarchy-update-system-pkgs; do \
      ln -s omarchy-stand-in "$name"; \
    done \
 && mkdir -p /usr/lib/omarchy/mac-boot \
 && ln -s /app/bin/omarchy-stand-in /usr/lib/omarchy/mac-boot/update-verify
