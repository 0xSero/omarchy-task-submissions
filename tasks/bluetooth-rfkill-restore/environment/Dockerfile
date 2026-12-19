FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
COPY sim/ /opt/rfkill-sim/
COPY files/ /tmp/files/
RUN set -eu; \
    chmod 755 /opt/rfkill-sim/rfkill /opt/rfkill-sim/bluetoothctl /opt/rfkill-sim/simctl \
              /opt/rfkill-sim/notify-send /opt/rfkill-sim/logger; \
    ln -s /opt/rfkill-sim/rfkill /usr/bin/rfkill; \
    ln -s /opt/rfkill-sim/bluetoothctl /usr/bin/bluetoothctl; \
    ln -s /opt/rfkill-sim/simctl /usr/local/bin/simctl; \
    ln -s /opt/rfkill-sim/notify-send /usr/local/bin/notify-send; \
    ln -s /opt/rfkill-sim/logger /usr/local/bin/logger; \
    mkdir -p /etc/udev/rules.d /etc/systemd/system /home/demo/.local/bin /home/demo/.config/hypr \
             /run/user/1000 /var/lib/rfkill-sim; \
    install -m 755 /tmp/files/bluetooth-rfkill-guard /usr/local/bin/bluetooth-rfkill-guard; \
    install -m 644 /tmp/files/90-bluetooth-boot-block.rules /etc/udev/rules.d/90-bluetooth-boot-block.rules; \
    install -m 644 /tmp/files/bluetooth-boot-block.service /etc/systemd/system/bluetooth-boot-block.service; \
    install -m 755 /tmp/files/bluetooth-toggle /home/demo/.local/bin/bluetooth-toggle; \
    install -m 644 /tmp/files/bindings.conf /home/demo/.config/hypr/bindings.conf; \
    chown -R 1000:1000 /home/demo /run/user/1000; chmod 700 /run/user/1000; \
    rm -rf /tmp/files; \
    simctl boot
ENV HOME=/home/demo XDG_RUNTIME_DIR=/run/user/1000 PATH=/home/demo/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
WORKDIR /home/demo
