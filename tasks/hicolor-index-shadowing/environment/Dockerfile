FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ENV HOME=/home/demo \
    XDG_DATA_HOME=/home/demo/.local/share \
    XDG_DATA_DIRS=/home/demo/.local/share/flatpak/exports/share:/var/lib/flatpak/exports/share:/usr/local/share:/usr/share
COPY sim/ /opt/desktop-sim/
COPY system-hicolor-index.theme /usr/share/icons/hicolor/index.theme
COPY user-hicolor-index.theme /home/demo/.local/share/icons/hicolor/index.theme
COPY build_fixtures.py /tmp/build_fixtures.py
RUN python3 /tmp/build_fixtures.py && rm /tmp/build_fixtures.py \
 && install -m 755 /opt/desktop-sim/app-icons /usr/local/bin/app-icons \
 && install -m 755 /opt/desktop-sim/icon-lookup /usr/local/bin/icon-lookup \
 && rm /opt/desktop-sim/app-icons /opt/desktop-sim/icon-lookup
WORKDIR /home/demo
