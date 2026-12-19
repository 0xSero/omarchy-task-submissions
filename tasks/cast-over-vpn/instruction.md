When I cast my screen to the living-room TV (Chromecast built-in) with
FluxCast while my VPN is connected, the TV shows the Cast icon for a moment
and then drops back to its home screen. FluxCast keeps saying it's casting.

This container stands in for my laptop. FluxCast is in `/app/fluxcast`
(`python3 /app/fluxcast/main.py --protocol cast`) and runs as my normal user.
There is no real network here: interfaces and routes come from the `netsim`
module (the `ip` command reads the same state), the TV is simulated by
`castlib`, and the firewall is `ufw` with its usual files under `/etc/ufw`.
`NETSIM_STATE` and `CASTLIB_DEVICES` point them at other layouts.

Make casting work. Keep the VPN and routing as they are. It must keep working
with the VPN off and when I'm docked on Ethernet with Wi-Fi still connected,
and `--host`, `--port`, `--tv-ip` and `--device-name` must keep working.
Don't make the laptop more exposed: the firewall stays on with its default
policy and existing rules, and nothing new may be reachable from outside my
home network (192.168.50.0/24). If you change the firewall, change ufw's user
rules (the `ufw` command or `/etc/ufw/user.rules` / `user6.rules`).
