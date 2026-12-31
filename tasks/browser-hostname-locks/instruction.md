After I rename this computer with `omarchy setup hostname` (`/app/bin/omarchy-setup-hostname`), Chromium, Brave, and the other Chromium-family browsers refuse to start. They complain that the profile is in use on another computer.

Fix `/app/bin/omarchy-setup-hostname` so a rename still changes the hostname and those browsers can open their profiles again.

Invalid hostnames must still be rejected and must leave the machine unchanged. Profiles that belong to a different computer must stay as they are.
