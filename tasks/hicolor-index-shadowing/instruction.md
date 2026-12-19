A couple of weeks ago I fixed Telegram's tray icon: the Omarchy bar showed a
placeholder instead of the monochrome paper plane, and now it shows the plane
for idle, unread and muted. Since then Pinta's toolbox, layer and effect
buttons are all red missing-icon marks. I'm not sure what else broke.

Fix it in my user icon setup under `/home/demo`. `/usr` belongs to system
packages and the Flatpak exports belong to Flatpak, so don't change them.
Telegram's tray icons must keep working. Every other app should get its icons
again the way it did before the Telegram fix, including apps I install later.

`app-icons --all` shows what each app's toolkit resolves, and `icon-lookup`
looks up a single icon name.
