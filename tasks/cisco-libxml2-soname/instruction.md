My university VPN client, Cisco Secure Client in `/opt/cisco/secureclient`,
stopped working after the last system update. The UI doesn't open and the
agent service keeps failing (its log is in `/var/log/vpnagentd.log`).

Get `/opt/cisco/secureclient/bin/vpnagentd` and `vpnui` working again
(`vpnagentd --check` should report the profile as ok).

- Keep the system managed by pacman: every library the VPN client loads must
  belong to an installed package. This machine is offline, and the packages
  it can install are in `/var/cache/pacman/pkg`.
- Don't break anything else on the system.
- It has to keep working after the next system update and after I reinstall
  the Cisco client from the tarball in `/root/Downloads`.
- It runs as a system service, so it must work without anything from my login
  environment.

The grader keeps your changes in `/usr/lib`, `/usr/bin`, `/usr/local`, the
dynamic linker configuration in `/etc`, `/opt` and `/var/lib/pacman`.
