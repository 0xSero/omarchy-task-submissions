FROM debian:bookworm-slim@sha256:8fc23199a66929a35c183c2592c022cd5a99f07fd512fc0e1b9cee4b7329fe2c

RUN apt-get update -qq \
    && apt-get install -y -qq --no-install-recommends \
        lua5.4 \
        python3 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY bin/ /app/bin/
COPY omarchy/ /app/omarchy/
COPY home/ /app/home/
RUN chmod +x /app/bin/hyprland-sim \
    && chmod -R a-w /app/omarchy
