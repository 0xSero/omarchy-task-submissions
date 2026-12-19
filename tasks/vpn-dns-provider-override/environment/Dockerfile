FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
# bin/omarchy-dns and bin/omarchy-network-captive-dns are the stock scripts from
# omacom/omarchy at 12aab4e9ccaf62b907d13be356c881f7afa251e9 (base of PR #14350).
RUN apt-get update && apt-get install -y --no-install-recommends gawk && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY bin/ /app/omarchy/bin/
COPY stub-bin/ /usr/local/bin/
RUN chmod 0755 /app/omarchy/bin/* /usr/local/bin/* && \
    ln -sf "$(command -v python3)" /usr/bin/python3 && \
    ln -sf /app/omarchy/bin/omarchy-dns /usr/bin/omarchy-dns && \
    ln -sf /app/omarchy/bin/omarchy-dns-dispatch /usr/bin/omarchy-dns-dispatch && \
    mkdir -p /etc/NetworkManager/conf.d /etc/NetworkManager/dispatcher.d /etc/systemd /run/lock /var/lib/omarchy-dns-test /home/demo && \
    printf '[Resolve]\nDNSOverTLS=no\n' >/etc/systemd/resolved.conf
ENV HOME=/home/demo OMARCHY_PATH=/app/omarchy PATH=/app/omarchy/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin
