# Fix credential rollback when switching from a signed-out primary account

I have two accounts configured in Omarchy for both Claude (`main` and `work`) and Gemini/agy (`main` and `work`). When `main` (the primary home) is signed out and I switch to `work`, a failed or blocked switch leaves `work`'s login copied into the primary home (and, for Gemini, into the system keyring via `secret-tool`) while `registry["seated"]` still says `main`.

This breaks in two real ways:

1. **Interrupted or failing write:** If updating the primary home fails partway through (for example, writing `~/.claude.json` or `~/.gemini/antigravity-cli/antigravity-oauth-token` fails after credentials or keyring entries were already written), the switch exits non-zero, `registry["seated"]` remains `main`, and `work`'s credentials are left duplicated in both homes (or stuck in the keyring). For Claude, duplicating a single-use refresh token breaks both sessions on the next refresh.
2. **Process starts holding the source home during the switch:** If a session begins using `work`'s home before the post-move blocker check runs, the switch reports that it stayed on `main` and returns the holder PID, yet leaves `work`'s login in the primary home (and keyring). On the very next `refresh` or switch, state reconciliation sees the duplicate login and silently flips `registry["seated"]` to `work` while the holder process is still running.

Fix `/app/omarchy-agent-account-state` so that:

- On **any** failed write or blocked switch from a signed-out primary home (for both `claude` and `agy`), the primary home and keyring are restored cleanly to their prior state with no leaked credentials, no leaked `oauthAccount` profile entry, and no leaked `secret-tool` keyring slots, while keeping the source account's login intact and leaving `registry["seated"]` unchanged.
- Non-auth data in `~/.claude.json` (such as `mcpServers` and `editorMode`) is preserved verbatim.
- Rollback on a blocked switch does not deadlock against already-held lock directories.
- If a write fails and cleanup encounters a keyring error, the original failure is preserved rather than masked.
- Healthy switches (both from a signed-in primary account and from a signed-out primary account), as well as blocked switches when the primary account is signed in, keep working normally.
