I set up my AirPods Pro 2 on my ASUS Zenbook 14 UX3480QA (Omarchy, Snapdragon X). I
installed Pods for them and turned on BlueZ's Experimental setting, as Pods asks. They
pair and connect, but play no sound: within a few seconds the audio falls back to the
laptop speakers, and the AirPods drop off and come back on their own. Calls don't work
either. They are in my ears now and reconnect by themselves.

Fix this properly. I don't want a workaround that slows Bluetooth down or turns features
off: music, calls (the hands-free profile), the Pods microphone and Pods' case battery
all need to work. It has to keep working after a reboot and after updates, and
`pacman -Qkk` should stay clean.

This container has no radio. The laptop's Bluetooth stack is simulated from
measurements on the real machine: `journalctl`, `dmesg`, `btmgmt`, `bluetoothctl`,
`btmon`, `hcitool`, `rfkill`, `pw-play`, `pw-record`, `pactl`, `systemctl`, `pacman` and
`pods` are stand-ins that model it, and `reboot` restarts the simulated machine. The
grader copies only `/usr/lib/firmware`, `/etc/systemd/system`, `/etc/bluetooth`,
`/etc/wireplumber`, `/usr/local/sbin`, `/usr/local/lib/systemd`, `/opt`, `/root`,
`/home/demo/.config` and `/home/demo/.local/state`; symlinks with absolute targets are
not preserved.
