FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
# Simulated laptop: network state (netsim + `ip`), firewall (`ufw` + ufwsim),
# Chromecast receiver (castlib). No real network is used.
COPY sim/ /usr/local/lib/python3.12/site-packages/
COPY bin/ip bin/ufw /usr/local/bin/
COPY etc/ /etc/
COPY fluxcast/ /app/fluxcast/
RUN chmod 0755 /usr/local/bin/ip /usr/local/bin/ufw \
 && mkdir -p /var/log/castlib \
 && touch /var/log/ufw.log
WORKDIR /app
