# Reproduction layout

The volume and OSD commands and the three JavaScript models come from Omarchy
revision `869d3c3a926a7ae9d70486c2943ba894f31c865d`. The virtual microphone
singleton comes from the same revision. Its input node is supplied by the
fixture in place of Quickshell's PipeWire singleton. See LICENSE.omarchy.

The panel and OSD QML preserve the route-sensitive behavior of the original
widgets in a small headless shell. Quickshell runs the actual QML components,
IPC, event streams, subprocesses and timers. The `repro` fixtures stand in for
the audio daemon, the audio nodes and the Omarchy shell launcher. The reduction
does not use a sound card, Wayland compositor or user session.
