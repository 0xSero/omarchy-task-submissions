FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
COPY bin /app/bin
COPY stubs /opt/omarchy-stubs
RUN chmod 755 /app/bin/omarchy-screenrecord-start /app/bin/omarchy-screenrecord-stop \
        /app/bin/omarchy-screenrecord-status /opt/omarchy-stubs/* \
    && mkdir -p "/home/demo/.config" "/home/demo/Client Demos" /home/demo/Videos \
    && printf 'XDG_VIDEOS_DIR="$HOME/Client Demos"\n' >/home/demo/.config/user-dirs.dirs
ENV HOME=/home/demo PATH=/opt/omarchy-stubs:/app/bin:/usr/local/bin:/usr/bin:/bin
