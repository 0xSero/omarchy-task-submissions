After an agent CLI upgrade, editors sometimes hang on launch and Claude’s
Codex subprocess uses the wrong subscription. The panel has also rotated
accounts with automatic switching off, forgotten concurrent usage samples
and lost refreshed Claude logins. Repair the offline Omarchy model in
`/app/bin/omarchy-agent-account-{dispatch,exec,threshold}` and
`/app/lib/account_state.py`. Only these four files are collected. Keep the
commands executable and the existing Python entry points and CLI formats.
Run `/app/reproduce.sh` for a disposable example using synthetic logins.

### Launchers

* `omarchy-agent-account-dispatch [providers...]` reconciles just the named
  providers, or all of claude, codex and grok with no arguments. Ignore
  unsupported names. In `$HOME/.local/state/omarchy/agent-accounts/bin`,
  atomically publish a complete executable wrapper for each installed CLI.
  Stage the temporary file in the same directory as the destination wrapper
  before renaming it into place. Remove the wrapper when the CLI is absent.
  Leave unrelated files alone.
* At both install and launch time, look for the first executable regular file
  named for the provider on PATH, skipping every directory whose **physical**
  path ends in `/omarchy/agent-accounts/bin`. Aliases, trailing slashes and
  other homes are common. The wrapper must use the current PATH at launch,
  forward arguments intact and return the CLI's exit status. If it disappeared,
  remove only this home's wrapper for that provider, write
  `<provider>: command not found` followed by a newline to stderr (and
  nothing to stdout) and exit 127.
* Put this home's dispatcher directory first for subprocesses and retain
  ordinary PATH entries in order. A nested provider must dispatch independently.
  For Claude, Codex and Grok respectively, a nonempty `CLAUDE_CONFIG_DIR`,
  `CODEX_HOME` or `GROK_HOME` wins over the selected home. Export the effective
  path in both that variable and `OMARCHY_AGENT_<UPPERCASE_PROVIDER>_HOME`.
  Preserve the other providers' variables. Launching must leave registries alone.

### Preferences and state

* `omarchy-agent-account-threshold [provider] [percent]` prints the current
  or newly set integer. Resolve an omitted provider through `omarchy-default-agent`
  for both reads and writes. Only decimal digits representing 1 through 100
  are valid. Invalid arguments or an unsupported/unset default must give a
  diagnostic and nonzero exit without creating or changing any registry.
  An explicit supported provider works independently of the default.
* The state command stores one `registry.json` per provider under
  `$HOME/.local/state/omarchy/agents/accounts/<provider>/`. Preserve the
  existing registry JSON schema and add no extra fields. Keep extension
  fields, account order and implicit main defaults. Registered accounts have
  unique IDs and absolute home paths. Coordinate every read-modify-write
  with an exclusive `fcntl.flock` on the usage collector's persistent lock file
  `$HOME/.local/state/omarchy/agents/accounts/<provider>/.lock`.
  Read after locking. Publish JSON via a same-directory temporary file and
  `os.replace`. Concurrent writers must retain one another's changes and
  unlocked readers must always see complete snapshots.
* `omarchy-agent-account-state usage PROVIDER ID PERCENT` calls
  `evaluate_usage(provider, account_id, percent)`. Record each sample (0–100).
  In the returned JSON, `notify` is true exactly when the sampled account
  was active and the sample meets or exceeds the threshold. Only then return
  a recommended ID in `candidate`, otherwise null. Switch only on such an
  alert with `auto_switch` true and an eligible candidate. Return the resulting
  `active` ID. Without consent or a candidate, keep the current login.
* `select_failover(provider)` (state command `select PROVIDER`) is read-only
  and returns the best alternative ID or null, independent of consent.
  Both selection paths exclude the active account, IDs in `RESERVED_IDS`,
  disabled accounts, non-directory or missing homes and usage at or above
  threshold. Choose lowest usage, breaking ties in registry order.
* Manual `use PROVIDER ID` and automatic changes share the same login behavior.
  Codex and Grok run directly in the active account's home. Claude always
  runs in `$HOME/.claude` unless overridden. The fixtures give each registered
  Claude account (including main) its own storage directory separate from
  the live directory. Before switching, save the live `.credentials.json`
  back to the outgoing directory, then seat the incoming credentials in
  the live directory. Replace each file atomically,
  preserve its full contents and keep credential files private (`0600`).
  Re-selecting the active ID must leave the live login intact. If the
  incoming credential file is missing, fail without changing the active
  ID or live login. Leave settings, hooks, skills and
  shared links untouched. Never put credential material in registry data.
