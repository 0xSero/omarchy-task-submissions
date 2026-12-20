FROM debian:bookworm-slim@sha256:8fc23199a66929a35c183c2592c022cd5a99f07fd512fc0e1b9cee4b7329fe2c

RUN apt-get update -qq \
    && apt-get install -y -qq --no-install-recommends \
        dbus \
        gnome-keyring \
        libsecret-tools \
        python3 \
        python3-dbus \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY bin/ /app/bin/
COPY make-demo.py /app/make-demo.py
RUN chmod +x /app/bin/omarchy-repair-login /app/bin/omarchy-unlock-keyring \
    && python3 /app/make-demo.py /app/demo
