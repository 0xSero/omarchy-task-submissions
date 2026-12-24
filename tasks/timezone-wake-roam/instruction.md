My laptop offered the same time change twice after waking. A slower check
then replaced the new card with an older destination. Clicking it after I
switched networks actually changed my clock.

Run `/app/demo`. Repair `/app/bin/omarchy-network-suggest-timezone`, the
only file transferred to the verifier. Separate invocations share
`$XDG_RUNTIME_DIR`. Use the commands on `PATH` in `bin/station`. They replace
NetworkManager, the location service and the desktop. Leave their private
fixture files and variables alone. Never contact a network or set a real
clock. All skips and expected tool failures should exit 0.

### Check (no arguments)

* Inspect both `ip route get 1.1.1.1` and `ip route get 2606:4700:4700::1111`.
  Nonzero means that family is unavailable. Require at least one route.
  Every successful reply must have a `dev NAME` field and agree on the
  device. Query `nmcli -g GENERAL.TYPE,GENERAL.CON-UUID device show NAME`.
  Require `wifi` or `ethernet` and a lowercase hex UUID in 8-4-4-4-12 form.
  If uncertain, skip **before** any location request.
* Read the current zone as in the script. Call `omarchy-geo-timezone` once,
  without arguments. After it returns, recheck the routes, profile UUID
  and current zone. Discard a stale result. Checks may overlap. A later
  lookup started on that profile supersedes any older one, even if it
  fails. A slow request must not hold up another check or a click.
* Accept a single exact zone from `timedatectl list-timezones`. Compare
  both local `HH:MM` values at the same supplied Unix second `$OMARCHY_EPOCH`.
  Stay silent if they match. Otherwise call `omarchy-timezone-offer UUID
  FROM TO HERE THERE`. On success it prints an opaque card ID.
* Remember the latest successfully posted card per profile for this login.
  Suppress a repeat of its FROM/TO pair, even across wakes. A different
  successful offer replaces it. A failed post changes nothing. Never
  apply a suggestion automatically.

### Click (`switch ID UUID FROM TO`)

Only honor an exact match for the live profile's latest card. Recheck
route eligibility, current zone, target validity and the local times at
click time. Do not geolocate or post a card. Call `omarchy-apply-timezone
TO` once if still valid. On success forget just that card and call
`omarchy-clock-refresh` once. A skipped or failed click leaves it available
for an explicit retry. An old click must never consume a newer card, even
for the same zone pair.
