FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
# install/hardware/intel/video-acceleration.sh is the stock script from
# omacom/omarchy at f0dc841c9926b495d07fe6abfa725425179f903f (base of PR #8514).
WORKDIR /app
COPY bin/ /app/omarchy/bin/
COPY install/ /app/omarchy/install/
COPY stub-bin/ /usr/local/bin/
RUN chmod 0755 /app/omarchy/bin/* /usr/local/bin/* && \
    mkdir -p /home/demo/pci/0000:00:02.0 && \
    printf '0x8086\n' >/home/demo/pci/0000:00:02.0/vendor && \
    printf '0x030000\n' >/home/demo/pci/0000:00:02.0/class && \
    printf '0x0416\n' >/home/demo/pci/0000:00:02.0/device
ENV HOME=/home/demo OMARCHY_PATH=/app/omarchy OMARCHY_PCI_DEVICES_PATH=/home/demo/pci PATH=/app/omarchy/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin
