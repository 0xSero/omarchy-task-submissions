# Add declarative `--tailscale` exposure to the localai CLI

`localai` manages a single background model server. Add a `--tailscale` flag to
`start` and `serve` so a model can be published to the tailnet, and wire the
exposure into the server lifecycle. Fix `/app/cli.py`; leave
`/app/profiles.json` unchanged.

The CLI is offline except for invoking the `tailscale` executable found on
`PATH`. Profiles are read from the file in `LOCALAI_PROFILES`, or
`/app/profiles.json` when unset. A model may be selected by profile id or
alias and is stored/reported by its canonical id. The managed server state is
persisted as JSON at `<LOCALAI_HOME>/server.json` (default
`/app/.localai/server.json`) so that separate CLI invocations observe the same
server. The port comes from `server.port` in the config (default 8088).

## Commands

- `start <model> [--ctx N] [--tailscale]`
- `serve <model> [--ctx N] [--tailscale]`
  Both persist the managed server and print `Started <canonical-model> on port
  <port>` (or `Serving ...` for `serve`) and exit 0.
- `stop`: unload the managed server and exit 0. If none is running, print
  `No model is running` and do not invoke `tailscale`.
- `status`: when running, print lines containing `model: <id>`, `port:
  <port>`, and either `tailscale: exposed on the tailnet` or `tailscale: not
  exposed`. When no server is running, print `status: not running`.
- `ask <model> "<prompt>"`: print a small JSON plan; it must never invoke
  `tailscale` or modify `server.json` or the tailnet mapping.
- `models`: list configured model ids; it must never invoke `tailscale` or
  modify server/exposure state.

## Tailscale exposure contract

To expose the server, run exactly:

```
tailscale serve --bg --http=<port> http://127.0.0.1:<port>
```

To remove an exposure, run:

```
tailscale serve --http=<port> off
```

The flag is declarative for every `start`/`serve` invocation:

- With `--tailscale`: ensure the port is exposed (re-applying an existing
  mapping is safe), persist the server as exposed, and after starting print
  `Tailnet: http://<host>:<port>/v1`. `<host>` is `Self.DNSName` from
  `tailscale status --json` with a single trailing dot removed. If exposing
  fails (nonzero exit), the command must exit nonzero, print an error to
  stderr, and must not leave a managed server marked as exposed.
- Without `--tailscale`: if the managed server was exposed, remove the mapping
  and persist it as not exposed. If it was already not exposed (or none
  existed), do not invoke `tailscale` at all.
- Switching models with `start`/`serve` follows the same rule: switching with
  the flag leaves the port exposed for the new model, switching without it
  removes a previous exposure.
- `stop` removes the exposure only if the managed server was exposed, then
  clears the server state. `stop` on an unexposed server must not invoke
  `tailscale`.

Removal is best-effort: a nonzero removal whose output mentions `handler does
not exist` (the mapping was already removed by hand) counts as success and
must not fail the command. Any other removal failure must still let `stop`
finish stopping the server, but must print a warning to stderr. A missing
mapping during a declarative `start`/`serve` without `--tailscale` is likewise
tolerated.

When a `start --tailscale` fails to expose the port, a later `start` without
the flag must not think the failed server was exposed.
