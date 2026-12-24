FROM debian:bookworm-slim@sha256:8fc23199a66929a35c183c2592c022cd5a99f07fd512fc0e1b9cee4b7329fe2c
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3-gi gir1.2-glib-2.0 dbus-daemon python-is-python3 \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY *.py ./
