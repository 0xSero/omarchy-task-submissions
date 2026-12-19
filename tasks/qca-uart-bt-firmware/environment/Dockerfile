FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
COPY sim /usr/lib/bt-sim/src
COPY files /tmp/files
# The simulator ships as bytecode only, and each tool is a small wrapper around it.
RUN set -eu; \
    cd /usr/lib/bt-sim; \
    python3 src/mkfirmware.py /; \
    cp src/simlib.py src/cli.py .; \
    python3 -m compileall -q -b simlib.py cli.py; \
    rm -rf src simlib.py cli.py __pycache__; \
    for t in journalctl dmesg btmgmt bluetoothctl btmon hcitool rfkill pw-play pw-record pactl systemctl reboot pacman pods strings uname; do \
      printf '#!/bin/sh\nexec python3 /usr/lib/bt-sim/cli.pyc %s "$@"\n' "$t" > /usr/bin/$t; chmod 755 /usr/bin/$t; \
    done; \
    install -Dm644 /tmp/files/main.conf /etc/bluetooth/main.conf; \
    install -Dm644 /tmp/files/pods-settings.json /home/demo/.local/state/pods/settings.json; \
    mkdir -p /home/demo/.config/wireplumber/wireplumber.conf.d /usr/local/lib/systemd/system; \
    rm -rf /tmp/files; \
    python3 -c "import sys; sys.path.insert(0, '/usr/lib/bt-sim'); import simlib; simlib.boot()"
WORKDIR /root
