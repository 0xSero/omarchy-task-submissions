#!/bin/bash
set -eu

sed -i 's/login_command=(agy acp --login)/login_command=(agy login)/' /app/bin/omarchy-agent-account-add

cat > /app/bin/omarchy-agent-usage-agy <<'PY'
#!/usr/bin/env python3
"""Collect Gemini (Antigravity / agy) usage JSON for the Omarchy agents panel."""

import json
import re
import subprocess
from pathlib import Path

TOKEN_DIR = Path.home() / ".gemini" / "antigravity-cli"
TOKEN_FIELDS = ("id_token_email", "access_token", "refresh_token", "token", "user_tier")


def command(args, timeout=3):
  try:
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=timeout)
  except (OSError, subprocess.SubprocessError, UnicodeError):
    return ""


def field(data, key):
  value = data.get(key)
  return value.strip() if isinstance(value, str) else ""


def session(raw):
  try:
    data = json.loads(raw)
  except ValueError:
    return None
  if not isinstance(data, dict) or not any(field(data, key) for key in TOKEN_FIELDS):
    return None
  return {"account": field(data, "id_token_email"), "tier": field(data, "user_tier")}


def stored_session(suffix):
  raw = command(["secret-tool", "lookup", "service", "gemini", "username", "antigravity" + suffix])
  entry = session(raw)
  if entry:
    return entry
  try:
    return session((TOKEN_DIR / ("antigravity-oauth-token" + suffix)).read_text(encoding="utf-8"))
  except (OSError, UnicodeError):
    return None


def status_session():
  output = command(["agy", "login", "--status"])
  match = re.fullmatch(r"Signed in as ([^\s@]+@[^\s@]+)", output.strip())
  if match:
    return {"account": match.group(1), "tier": ""}
  return None


def public_fields(data):
  for key in ("access_token", "refresh_token", "token"):
    data.pop(key, None)
  return data


def collect():
  entry = stored_session("-unified") or status_session() or stored_session("")
  if not entry:
    return {"status": "auth_required", "message": "Waiting for auth"}

  raw = command(["agy", "-p", "/usage", "--output-format", "json"], timeout=10)
  try:
    usage = json.loads(raw, object_hook=public_fields)
  except ValueError:
    usage = None
  if not isinstance(usage, dict):
    return {
      "status": "error",
      "account": entry["account"],
      "message": "Could not read Gemini usage",
    }

  limits = usage.get("limits")
  return {
    "status": "ok",
    "account": field(usage, "account") or entry["account"],
    "tier": field(usage, "tier") or entry["tier"],
    "limits": limits if isinstance(limits, list) else [],
  }


if __name__ == "__main__":
  print(json.dumps({"agent": "Gemini", **collect()}))
PY

chmod 0755 /app/bin/omarchy-agent-account-add /app/bin/omarchy-agent-usage-agy
