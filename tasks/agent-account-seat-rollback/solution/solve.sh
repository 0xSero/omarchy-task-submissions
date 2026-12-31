#!/bin/bash
set -eu

python3 - <<'PY'
from pathlib import Path

path = Path("/app/omarchy-agent-account-state")
text = path.read_text(encoding="utf-8")

old_block = '''    seated = take_login(provider, primary)
    login = take_login(provider, source)
    if seated:
      put_seated(provider, park, seated)
    try:
      put_seated(provider, primary, login)
    except BaseException:
      # Half a move would leave the primary naming two different accounts.
      # The parked copy is cleared by the next settle.
      if seated:
        put_seated(provider, primary, seated)
      raise
    users = seat_blockers(provider, source)
    if users:
      if seated:
        put_seated(provider, primary, seated)
      return users'''

new_block = '''    seated = take_login(provider, primary)
    login = take_login(provider, source)
    prior_claude_creds: str | None = None
    prior_claude_oauth_present = False
    prior_claude_oauth: Any = None
    prior_agy_keyring: dict[str, str | None] = {}
    prior_agy_files: dict[Path, str | None] = {}
    if not seated:
      if provider == "agy":
        prior_agy_keyring = {u: agy_keyring_lookup(u) for u in AGY_KEYRING_USERS}
        for name in AGY_TOKENS:
          token_path = primary / name
          prior_agy_files[token_path] = token_path.read_text(encoding="utf-8") if token_path.exists() else None
      else:
        creds_path = primary / ".credentials.json"
        prior_claude_creds = creds_path.read_text(encoding="utf-8") if creds_path.exists() else None
        config = account_config(claude_account_file(primary))
        prior_claude_oauth_present = "oauthAccount" in config
        prior_claude_oauth = config.get("oauthAccount")

    def restore_primary(*, suppress_errors: bool = False) -> None:
      try:
        if seated:
          put_seated(provider, primary, seated)
          return
        if provider == "agy":
          for username, value in prior_agy_keyring.items():
            if value is None:
              subprocess.run(["secret-tool", "clear", "service", "gemini", "username", username], capture_output=True, timeout=5, check=False)
              if not suppress_errors and agy_keyring_has(username):
                raise AccountError("Couldn't clear Gemini's sign-in from the keyring.")
            else:
              stored = subprocess.run(["secret-tool", "store", "--label=Antigravity CLI OAuth", "service", "gemini", "username", username], input=value, capture_output=True, text=True, timeout=5, check=False)
              read = subprocess.run(["secret-tool", "lookup", "service", "gemini", "username", username], capture_output=True, text=True, timeout=5, check=False)
              if not suppress_errors and (stored.returncode != 0 or read.stdout.strip() != value.strip()):
                raise AccountError("Couldn't restore the Gemini sign-in in the keyring.")
          for name, value in prior_agy_files.items():
            if value is None:
              name.unlink(missing_ok=True)
            else:
              write_private(name, value)
        else:
          creds_path = primary / ".credentials.json"
          if prior_claude_creds is None:
            creds_path.unlink(missing_ok=True)
          else:
            write_private(creds_path, prior_claude_creds)
          cfg_path = claude_account_file(primary)
          config = account_config(cfg_path)
          changed = False
          if prior_claude_oauth_present:
            if config.get("oauthAccount") != prior_claude_oauth:
              config["oauthAccount"] = prior_claude_oauth
              changed = True
          elif config.pop("oauthAccount", None) is not None:
            changed = True
          if changed:
            write_private(cfg_path, json.dumps(config, indent=2))
      except Exception:
        if not suppress_errors:
          raise

    if seated:
      put_seated(provider, park, seated)
    try:
      put_seated(provider, primary, login)
    except BaseException:
      # Half a move would leave the primary naming two different accounts or
      # leaking the target's sign-in when the primary was signed out.
      restore_primary(suppress_errors=True)
      raise
    users = seat_blockers(provider, source)
    if users:
      restore_primary(suppress_errors=False)
      return users'''

if old_block not in text:
    raise SystemExit("Expected seat() rollback block not found")
path.write_text(text.replace(old_block, new_block, 1), encoding="utf-8")
PY
chmod 0755 /app/omarchy-agent-account-state
