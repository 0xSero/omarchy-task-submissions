FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
COPY files/ /
RUN chmod 700 /var/lib/bluetooth /var/lib/bluetooth/* \
 && find /var/lib/bluetooth -mindepth 2 -type d -exec chmod 700 {} + \
 && find /var/lib/bluetooth -type f -exec chmod 600 {} + \
 && : > /var/log/systemctl.log
WORKDIR /root
