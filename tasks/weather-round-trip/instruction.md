# The temperature crossed the Atlantic

I pinned Paris, France in my Omarchy weather panel, switched to Paris, Texas, and switched back. After the spinner stopped, the bar showed the Texas temperature next to the French forecast. A retry on a train with flaky Wi-Fi also wiped out a useful reading. Changing units sometimes changes the temperature when I switch back.

Run `node /app/demo.cjs` to see an offline reproduction. This is a small JavaScript model of the bar and weather panel. There is no desktop, network or wall clock. Fix `/app/panel.cjs` and `/app/view.cjs`. Only those two files travel to a fresh verifier. Use Node built-ins.

## Interface

`require('/app/panel.cjs')()` creates one independent panel and returns its synchronous event handler. Each call accepts one event and returns a JSON snapshot with exactly these fields. Return a fresh snapshot that stays valid after later calls.

```json
{"name":"Paris","phase":"ready","unit":"C","current":0,"via":"wttr","days":[["2027-01-02",-3,4]]}
```

The first event is a refresh. More than one panel can be alive. The events are plain JSON and must stay unchanged.

- `{type:"refresh", id, place, today}` selects a location and requests both providers. IDs are opaque strings, unique within a panel. Place has a display `name`, a two-letter uppercase `country` and optionally numeric `lat` and `lon`. When both coordinates are present the pair identifies the location, even at zero. Otherwise use the exact country and name together. These two forms are distinct. Always show the latest name.
- `{type:"reply", id, via, body}` completes one provider. Only the first reply for each provider of the active request counts, including a failure. A new refresh supersedes all older requests, even if the location matches. Either reply can arrive first. A null body means failure.
- `{type:"unit", value}` selects `C`, `F` or `auto`. Initially auto. In this fixture auto means F for US and C elsewhere. The selection persists across refreshes.
- `{type:"day", today}` advances the displayed local date. Both day and refresh supply the correct date for the location. Dates are valid, zero-padded YYYY-MM-DD strings. Unit and date changes redraw immediately without starting or finishing a request.

## What may be shown together

Wait for both providers to finish before publishing a new snapshot. While waiting, keep the last successful snapshot for the same location (`updating`), or show `loading` if there is none. A location change discards that history, even on a round trip.

Prefer `wttr`'s `body.current_condition[0].temp_C`, falling back to `meteo`'s `body.current.temperature_2m`. If either works, show `ready` with that reading, its provider in `via`, and only the same request's meteo days. Missing daily data means an empty list. If neither works, keep the previous same-location snapshot as `stale` or show `unavailable` when none exists. With no snapshot, `current` and `via` are null and `days` is empty.

Meteo's `body.daily` has parallel `time`, `temperature_2m_min` and `temperature_2m_max` arrays. Pair entries by index. Ignore incomplete rows, inverted ranges and dates on or before today. Keep the first usable row for each date and show the earliest three in ascending order as `[date, low, high]`. Recompute this window on day changes, including while stale or updating.

Temperatures are finite Celsius numbers or nonblank decimal strings. Zero is valid. Missing values, nulls, blanks, booleans and nonnumeric readings are unavailable. Round with `Math.round` only for display, after converting to F with `c * 9 / 5 + 32` when requested.
