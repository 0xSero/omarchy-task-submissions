#!/bin/bash
# Show independent failures without using any installed logins or CLIs.
set -eu
export HOME
HOME=$(mktemp -d)
trap 'rm -rf -- "$HOME"' EXIT
unset CLAUDE_CONFIG_DIR CODEX_HOME GROK_HOME
bin="$HOME/.local/state/omarchy/agent-accounts/bin"
real="$HOME/vendor bin"
export PATH="$bin:$real:/app/bin:/usr/local/bin:/usr/bin:/bin"
mkdir -p "$real" "$HOME/.config/omarchy/defaults" "$HOME/.claude"
echo codex > "$HOME/.config/omarchy/defaults/agent"
for name in claude codex grok; do
  install -m755 /app/fixtures/sample/cli "$real/$name"
done

python3 - <<'PY'
import json
from pathlib import Path
root = Path.home() / ".local/state/omarchy/agents/accounts"
for provider in ("claude", "codex", "grok"):
    data = json.loads(Path("/app/fixtures/sample/registry.json").read_text())
    for row in data["accounts"]:
        home = root / provider / row["home"]
        home.mkdir(parents=True)
        row["home"] = str(home)
        if provider == "claude":
            (home / ".credentials.json").write_text(json.dumps({"demo": row["id"]}))
    (root / provider / "registry.json").write_text(json.dumps(data))
PY
echo '{"demo":"refreshed main"}' > "$HOME/.claude/.credentials.json"
state=omarchy-agent-account-state
dispatch=omarchy-agent-account-dispatch
threshold=omarchy-agent-account-threshold
"$dispatch"
echo "Nested launch should show the override and Codex Main"
CLAUDE_CONFIG_DIR="$HOME/custom" claude
ln -s "$bin" "$HOME/alias"
echo "A dispatcher alias should reach the real CLI"
PATH="$HOME/alias:$PATH" timeout 2 codex || echo "Alias failed or recursed"

echo "Threshold shorthand should print 85 and reject 101"
"$threshold" 85 || echo "Shorthand failed"
"$threshold" grok 101 && echo "Bad percentage accepted"
echo "An open registry snapshot should survive an update"
registry="$HOME/.local/state/omarchy/agents/accounts/codex/registry.json"
exec 3< "$registry"
before=$(cat "$registry")
"$threshold" codex 80
[[ $(cat <&3) == "$before" ]] || echo "Registry modified in place"
exec 3<&-
echo "An alert should recommend work and keep main active"
"$state" usage codex main 80
echo "After a round trip Claude should still have refreshed main"
"$state" use claude work
"$state" use claude main
cat "$HOME/.claude/.credentials.json"
echo
rm "$real/codex" "$real/grok"
echo "Stale Grok should exit 127 and remove itself"
grok || echo "Exit status $?"
"$dispatch"
echo "Only claude should still be installed"
ls "$bin"
