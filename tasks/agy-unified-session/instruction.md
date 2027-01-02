# Gemini sign-in and usage disagree after the agy 1.6.0 update

Adding a Gemini account fails before the OAuth callback. The panel shows
`stale@example.test` even though the active Google session belongs to
`active@example.test`. On machines without old credentials it can stay at
“Waiting for auth” even after a successful sign-in.

Fix only the two executables below. Keep them self-contained and directly
runnable. The offline `agy` and `secret-tool` commands on PATH and the existing
sessions in HOME let you reproduce the problem. Never print credential tokens
on stdout or stderr.

## /app/bin/omarchy-agent-account-add

Both `agy` and `gemini` should run `agy login` and exit zero only on success.
Never attempt the obsolete ACP login. Preserve the existing
`--events` protocol (`@@omarchy status` and `@@omarchy fail`) and keep normal
output free of event prefixes. Preserve the other providers’ login commands,
aliases and exit behavior. Unknown providers must fail without starting a login.

## /app/bin/omarchy-agent-usage-agy

The next panel refresh after adding an account must pick up the new session,
even if old credentials remain. Prefer unified credentials over legacy ones.
Within each format the keyring takes priority over the local token file.
If neither unified store is usable, a successful `agy login --status` reporting
`Signed in as <email>` on stdout still takes priority over legacy credentials.
Ignore failed status checks, even if they print an identity.

Allow missing commands and unreadable or malformed stores. A session record
needs at least one nonblank value in `id_token_email`, `user_tier`, `token`,
`access_token` or `refresh_token`. Empty objects and unrelated metadata
shouldn't block fallback.

Exit zero and print one JSON object with `agent: "Gemini"` and a `status` of
`"ok"`, `"auth_required"` or `"error"`.

- **ok** — When signed in, request `/usage` from agy in JSON format. Return
  its `limits`, `account` and `tier`. For each missing identity field, use the
  corresponding value from the winning session, or an empty string if unknown.
  Never mix in metadata from a lower-priority session.
- **auth_required** — With no usable session, return
  `message: "Waiting for auth"` without requesting `/usage`.
- **error** — If the usage command is unavailable, fails or returns anything
  other than a JSON object, include the session `account` and a nonempty,
  safe `message`. Omit `limits` and never echo raw command output.
