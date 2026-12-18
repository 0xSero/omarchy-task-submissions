FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
COPY files/ /
# Reproduce the state the November update left behind: entries regenerated
# by the new limine-update, then Omarchy's boot-menu migration.
RUN chmod 755 /usr/bin/limine-update /usr/bin/sudo \
 && limine-update 2>/dev/null \
 && bash /usr/share/omarchy/migrations/1791898365.sh
WORKDIR /root
