FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
COPY bin/ /app/omarchy/bin/
RUN chmod 0755 /app/omarchy/bin/* && \
    ln -sf "$(command -v python3)" /usr/bin/python3 && \
    mkdir -p /home/demo/.local/share/keyrings && \
    printf '[keyring]\ndisplay-name=Default keyring\nctime=1700000000\nmtime=1700000000\nlock-on-idle=false\nlock-after=false\n\n[1]\nitem-type=0\ndisplay-name=Proton VPN\nsecret=line1\n  line2\\tab\there\nctime=1700000001\nmtime=1700000001\n' \
      >/home/demo/.local/share/keyrings/Default_keyring.keyring && \
    chmod 0600 /home/demo/.local/share/keyrings/Default_keyring.keyring
ENV HOME=/home/demo OMARCHY_PATH=/app/omarchy PATH=/app/omarchy/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin
