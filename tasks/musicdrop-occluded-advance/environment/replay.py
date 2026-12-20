from app import MusicDropApp
from framework import Runtime

app = MusicDropApp(["moon.flac", "sunset.flac", "forest.flac"])
app.start_track("moon.flac")
app.player.queue(("end-file", "moon.flac"))
Runtime.step(app, visible=False, now=1.0)
print("hidden focus expected sunset.flac, got", app.current)
print("pending events", app.player.events)
