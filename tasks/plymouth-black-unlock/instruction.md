My laptop has an OLED screen, so I made the disk unlock screen at boot pure
black with grey text (`omarchy-plymouth-set '#000000' '#bebebe'`). Since the
Omarchy 4.5 update it is back to navy blue with light blue text.

Make it black (`#000000`) with `#bebebe` text again, and make it stay that way:
when omarchy-settings is updated, the next boot must still show black. The
updates should still bring me everything else upstream changes on that screen
(layout, images). Only the two colors are mine. Updates must keep working
without errors.

This machine has an offline `pacman`. Its packages are in
`/var/cache/pacman/pkg`, and
`pacman -U /var/cache/pacman/pkg/omarchy-settings-4.5.0-1` reinstalls the
current release. What the next boot shows comes from
`/boot/initramfs-linux.img`.

The grader starts from a fresh copy of this machine and keeps your changes in
`/etc/pacman.conf`, `/etc/pacman.d`, `/etc/plymouth`, `/usr/local`,
`/usr/share/plymouth`, `/usr/share/libalpm`, `/usr/share/omarchy`, `/boot` and
`/var/lib/pacman`. Then it installs newer omarchy-settings releases.
