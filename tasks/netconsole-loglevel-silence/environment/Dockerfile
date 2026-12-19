FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
COPY sysroot/ /app/sysroot/
COPY bin/ /app/bin/
COPY stand-ins/ /usr/local/bin/
RUN chmod 755 /app/bin/configure-hang-telemetry.sh /usr/local/bin/kmsg-emit /usr/local/bin/omarchy-sysctl \
 && mkdir -p /app/sysroot/var/log /app/sysroot/var/state \
 && touch /app/sysroot/var/log/kmsg.log \
 && printf '%s\n' \
      '192.0.2.10 watchdog: BUG: soft lockup - CPU#3 stuck for 26s! [kworker/3:1:412]' \
      '192.0.2.10 nvme nvme0: I/O 218 QID 4 timeout, aborting' \
      > /app/sysroot/var/log/netconsole-receiver.log \
 && omarchy-sysctl --system
