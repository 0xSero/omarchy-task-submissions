FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
COPY files/ /
COPY pkgs/ /var/cache/pacman/pkg/
# Install the packages as the November update left them: omarchy-settings
# 4.5.0 now owns the splash theme and replaced the recolored one.
RUN mkdir -p /var/lib/pacman/local /etc/pacman.d/hooks /boot \
 && printf '[options]\nHoldPkg = pacman glibc\n' > /etc/pacman.conf \
 && pacman -U /var/cache/pacman/pkg/omarchy-settings-4.5.0-1 >/dev/null \
 && pacman -U /var/cache/pacman/pkg/mkinitcpio-40-2 >/dev/null \
 && test -s /boot/initramfs-linux.img \
 && mv /var/log/pacman.log.history /var/log/pacman.log
WORKDIR /root
