On my Omarchy laptop, `omarchy-tailscale-receive` saves every file my other devices send over Taildrop into `~/Downloads` and announces it with a notification that opens the file when I click it. Yesterday one of those devices sent a `project.desktop`. I clicked the notification to see what it was, and the desktop I use runs a launcher when it is opened: the command on its `Exec=` line ran. Whoever sends a file chooses both its name and its contents.

Fix `/app/bin/omarchy-tailscale-receive` so that no received launcher (a file whose name ends in `.desktop`, in any letter case) can be started from its notification, neither by clicking it nor by any button on it.

Everything else must keep working:

- A launcher is still saved under the name it gets today, with its contents unchanged, and still announced once as a Taildrop notification with critical urgency and the usual headline naming the file.
- Every other file is announced exactly as today: the same headline, body, glyph and urgency, an image preview for images, and a click that runs `xdg-open` on the saved file.
- Clipboard transfers and earlier downloads are handled as today.

Every other command in `/app/bin` is a stand-in that logs its calls; the header of `/app/bin/omarchy-stand-in` explains how to make files arrive and what the notification arguments mean, for example `mkdir -p /tmp/outbox && echo hi >/tmp/outbox/notes.txt && bash /app/bin/omarchy-tailscale-receive --once /tmp/downloads`. Its `xdg-open`, like the other openers there, behaves like the desktop above. Only `/app/bin/omarchy-tailscale-receive` is graded.
