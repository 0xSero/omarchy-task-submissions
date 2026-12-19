FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
COPY bin/ /app/bin/
COPY stub-bin/lock-sim /usr/local/lib/lock-sim
# The stand-ins replace the real tools, so absolute paths reach them too.
RUN chmod 755 /app/bin/* /usr/local/lib/lock-sim && \
    for name in mount umount mountpoint; do \
      rm -f /usr/bin/$name && ln -s /usr/local/lib/lock-sim /usr/bin/$name; \
    done && \
    rm -f /usr/bin/findmnt && \
    for name in omarchy-hyprland-session-locked omarchy-keytap lock-demo; do \
      ln -s /usr/local/lib/lock-sim /usr/local/bin/$name; \
    done && \
    lock-demo reset
ENV PATH=/app/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/usr/sbin:/bin:/sbin
