Omarchy's account helper (`/app/omarchy-agent-account-state`) misidentifies
running CLI sessions when switching or removing accounts:

- It misses sessions whose provider home env var uses a relative path, `..`,
  trailing slash, or symlink.
- It treats an empty provider home env var (e.g. `CLAUDE_CONFIG_DIR=""`) as
  pointing at the caller's cwd.
- It misses `agy` sessions whose `HOME` is the same directory written
  differently.
- It misses primary CLI sessions launched through wrappers or runtimes with
  flags before the command or script.
- It falsely flags unrelated commands or inline code invocations that mention a
  provider-named file or stem.

Fix the process-matching logic in `/app/omarchy-agent-account-state` while
preserving all other behavior:

1. `home_users(provider, home)` returns a `list[int]` of PIDs (no duplicates,
   excluding the caller PID) whose provider home env var (`CLAUDE_CONFIG_DIR`,
   `CODEX_HOME`, `GROK_HOME`, or `HOME`) resolves to the same canonical
   directory as `home`:
   - Relative values are relative to that process's working directory.
   - Follow symlinks and collapse `.`, `..`, and trailing slashes.
   - Ignore unset or empty values.
   - Skip processes whose `/proc/<pid>` files vanish or cannot be read.
2. `primary_users(provider)` returns a `list[int]` of PIDs (no duplicates,
   excluding the caller PID) running `provider` as the primary account:
   - Direct match: `argv[0]` in `/proc/<pid>/cmdline` has basename exactly
     equal to `provider` (e.g. `codex`, not `codex.py`, `codex.log`, or
     `codex.md`).
   - Wrapper/runtime match: follow `env` (skipping options, including
     value-taking flags and `--option=value`, and `NAME=VALUE` assignments,
     including chained `env` wrappers) and shells (`sh`, `bash`, `dash`, `zsh`),
     Python (`python`/`python3*`), and JS runtimes (`node`, `nodejs`, `bun`,
     `deno`, including `deno run`), skipping options (including options that
     take a separate value such as `python3 -W ignore` or `bash -O extglob`,
     and inline `--option=value` forms), and require the executed command or
     script basename to equal `provider`.
   - Do not match inline/stdin code, scripts whose basename does not equal
     `provider`, or unrelated commands referencing provider-named files:
     - Limit `-c` and `-s` to shells (`sh`, `bash`, `dash`, `zsh`); `bash -e`
       and `bash -p` are real sessions, not inline code.
     - Limit `-c` and `-m` (including inline `-c...` / `-m...`) to Python.
     - Limit `-e`, `--eval`, `-p`, `--print` (including inline `--eval=...`,
       `--print=...`, `-e...`, `-p...`, and `deno eval`) to `node`, `nodejs`,
       `bun`, and `deno`.
   - For `agy`, if `HOME` is unset the process still matches; if `HOME` is set,
     its canonical path (relative values are relative to that process's working
     directory, following symlinks and collapsing `.`, `..`, and trailing
     slashes) must equal the resolved current `HOME`; an empty `HOME` or any
     other directory does not match.
   - For other providers, any non-empty provider home env var excludes the
     process; an empty or unset value does not.
   - Skip processes whose `/proc/<pid>` files vanish or cannot be read.
3. `remove` must exit non-zero while a real holder is running. `use agy` still
   exits 0 and reports the holder as `"staying": true` in its JSON. With only
   empty env vars or unrelated commands, `remove` succeeds (updating the
   registry and removing the account home, or promoting the successor for
   primary) and `use agy` reports `"staying": false`.
