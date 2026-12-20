This reproduction keeps the notification persistence section and serialization
from the Omarchy revision in upstream-revision. A small IPC shell supplies the
live-row display boundary and simulates notification arrivals and the DND toggle.
FileView, the event loop, failed writes and reloads, and atomic filesystem writes
are real Quickshell behavior. Only the display is headless. The fixture enables
FileView error logging to make the filesystem regression visible.
