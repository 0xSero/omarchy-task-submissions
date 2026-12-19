FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
RUN useradd -m -s /bin/bash demo \
 && mkdir -p /app/bin /etc/ufw /etc/wireguard
COPY wg_punch.py /app/wg_punch.py
COPY ops-sync /app/ops-sync
COPY bin/wg /app/bin/wg
COPY bin/wg-quick /app/bin/wg-quick
COPY ufw/user.rules.mock /etc/ufw/user.rules.mock
COPY wg/wg0.conf /etc/wireguard/wg0.conf
RUN chmod 0644 /app/wg_punch.py /etc/ufw/user.rules.mock \
 && chmod 0755 /app/ops-sync /app/bin/wg /app/bin/wg-quick \
 && chmod 0600 /etc/wireguard/wg0.conf
ENV PATH="/app/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
WORKDIR /app
