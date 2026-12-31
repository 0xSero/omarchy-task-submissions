#!/bin/bash
set -eu

python3 - <<'PY'
from pathlib import Path

path = Path("/app/omarchy-agent-account-state")
source = path.read_text(encoding="utf-8")

old = """def home_users(provider: str, home: Path) -> list[int]:
  wanted = f"{PROVIDERS[provider]['home_env']}=".encode()
  resolved = home.resolve()
  users = []
  for environ in Path("/proc").glob("[0-9]*/environ"):
    pid = int(environ.parent.name)
    if pid == os.getpid():
      continue
    try:
      entries = environ.read_bytes().split(b"\\0")
    except OSError:
      continue
    for entry in entries:
      if entry.startswith(wanted) and Path(entry[len(wanted):].decode(errors="replace")).resolve() == resolved:
        users.append(pid)
        break
  return users


# The CLI's processes started as the primary, which name no home: they're
# found by the program they run instead.
def primary_users(provider: str) -> list[int]:
  wanted = f"{PROVIDERS[provider]['home_env']}=".encode()
  # Every process has a HOME: an agy uses the seated sign-in when it's ours.
  own_home = f"HOME={Path.home()}".encode()
  users = []
  for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
    pid = int(cmdline.parent.name)
    if pid == os.getpid():
      continue
    try:
      args = cmdline.read_bytes().split(b"\\0")[:2]
      entries = (cmdline.parent / "environ").read_bytes().split(b"\\0")
    except OSError:
      continue
    if not any(arg and Path(arg.decode(errors="replace")).stem == provider for arg in args):
      continue
    if provider == "agy":
      if any(entry.startswith(wanted) and entry != own_home for entry in entries):
        continue
    elif any(entry.startswith(wanted) and len(entry) > len(wanted) for entry in entries):
      continue
    users.append(pid)
  return users"""

new = """def _env_value(entries: list[bytes], key: bytes) -> bytes | None:
  prefix = key + b"="
  value: bytes | None = None
  for entry in entries:
    if entry.startswith(prefix):
      value = entry[len(prefix):]
  return value


def _resolve_proc_path(pid: int, raw: bytes) -> Path | None:
  if not raw:
    return None
  target = Path(os.fsdecode(raw))
  try:
    if not target.is_absolute():
      target = Path(os.readlink(f"/proc/{pid}/cwd")) / target
    return target.resolve()
  except OSError:
    return None


def _is_env_assignment(arg: str) -> bool:
  if "=" not in arg:
    return False
  name = arg.split("=", 1)[0]
  return bool(name) and "/" not in name


def _is_python_runtime(name: str) -> bool:
  return re.fullmatch(r"python(\\d+(\\.\\d+)*)?", name) is not None


def _is_shell_runtime(name: str) -> bool:
  return name in {"sh", "bash", "dash", "zsh"}


def _is_js_runtime(name: str) -> bool:
  return name in {"node", "nodejs", "bun", "deno"}


def _strip_env(args: list[str]) -> list[str]:
  i = 1
  value_flags = {"-u", "--unset", "-C", "--chdir", "-S", "--split-string"}
  while i < len(args):
    arg = args[i]
    if arg == "--":
      i += 1
      break
    if arg in value_flags:
      i += 2
      continue
    if arg.startswith(("--unset=", "--chdir=", "--split-string=")):
      i += 1
      continue
    if arg.startswith("-") and arg != "-":
      i += 1
      continue
    break
  while i < len(args) and _is_env_assignment(args[i]):
    i += 1
  return args[i:]


def _strip_shell(args: list[str]) -> list[str]:
  i = 1
  value_flags = {"-o", "+o", "-O", "+O", "--rcfile", "--init-file"}
  while i < len(args):
    arg = args[i]
    if arg == "--":
      i += 1
      break
    if arg == "-":
      return []
    if arg in value_flags:
      i += 2
      continue
    if arg.startswith("--"):
      i += 1
      continue
    if len(arg) > 1 and arg[0] in "-+":
      consumed_next = False
      for ch in arg[1:]:
        if arg[0] == "-" and ch in {"c", "s"}:
          return []
        if ch in {"o", "O"}:
          consumed_next = True
      i += 2 if consumed_next else 1
      continue
    break
  return args[i:]


def _strip_python(args: list[str]) -> list[str]:
  i = 1
  value_flags = {"-W", "-X", "--check-hash-based-pycs"}
  while i < len(args):
    arg = args[i]
    if arg == "--":
      i += 1
      break
    if arg == "-" or arg in {"-c", "-m"}:
      return []
    if arg in value_flags:
      i += 2
      continue
    if arg.startswith("--"):
      i += 1
      continue
    if len(arg) > 1 and arg.startswith("-"):
      consumed_next = False
      for idx, ch in enumerate(arg[1:]):
        if ch in {"c", "m"}:
          return []
        if ch in {"W", "X"}:
          if idx + 1 == len(arg) - 1:
            consumed_next = True
          break
      i += 2 if consumed_next else 1
      continue
    break
  return args[i:]


def _strip_js(name: str, args: list[str]) -> list[str]:
  i = 1
  if name == "deno" and i < len(args):
    if args[i] == "run":
      i += 1
    elif args[i] == "eval":
      return []
  value_flags = {
    "-r", "--require", "--import", "--loader", "--experimental-loader",
    "-C", "--conditions", "--input-type", "--env-file", "--title",
    "--max-old-space-size", "--preload", "--watch-path", "--cpu-prof-dir",
    "--heap-prof-dir", "--diagnostic-dir", "--import-map", "--lock",
    "--config", "--cert", "--ext",
  }
  if name in {"bun", "deno"}:
    value_flags.add("-c")
  stop_flags = {"-e", "--eval", "-p", "--print"}
  while i < len(args):
    arg = args[i]
    if arg == "--":
      i += 1
      break
    if arg == "-":
      return []
    if arg in stop_flags or arg.startswith(("--eval=", "--print=")):
      return []
    if arg in value_flags:
      i += 2
      continue
    if arg.startswith("--"):
      i += 1
      continue
    if len(arg) > 1 and arg.startswith("-"):
      consumed_next = False
      for idx, ch in enumerate(arg[1:]):
        if ch in {"e", "p"}:
          return []
        if ch in {"r", "C"} or (name in {"bun", "deno"} and ch == "c"):
          if idx + 1 == len(arg) - 1:
            consumed_next = True
          break
      i += 2 if consumed_next else 1
      continue
    break
  return args[i:]


def _runs_provider(args: list[str], provider: str) -> bool:
  depth = 0
  while args and depth < 16:
    depth += 1
    first = args[0]
    if not first:
      return False
    base = Path(first).name
    if base == provider:
      return True
    if base == "env":
      args = _strip_env(args)
      continue
    if _is_shell_runtime(base):
      args = _strip_shell(args)
      return bool(args) and Path(args[0]).name == provider
    if _is_python_runtime(base):
      args = _strip_python(args)
      return bool(args) and Path(args[0]).name == provider
    if _is_js_runtime(base):
      args = _strip_js(base, args)
      return bool(args) and Path(args[0]).name == provider
    return False
  return False


def home_users(provider: str, home: Path) -> list[int]:
  key = PROVIDERS[provider]["home_env"].encode()
  resolved = home.resolve()
  users = []
  for environ in Path("/proc").glob("[0-9]*/environ"):
    pid = int(environ.parent.name)
    if pid == os.getpid():
      continue
    try:
      entries = environ.read_bytes().split(b"\\0")
    except OSError:
      continue
    raw = _env_value(entries, key)
    if not raw:
      continue
    target = _resolve_proc_path(pid, raw)
    if target is not None and target == resolved:
      users.append(pid)
  return users


# The CLI's processes started as the primary, which name no home: they're
# found by the program they run instead.
def primary_users(provider: str) -> list[int]:
  key = PROVIDERS[provider]["home_env"].encode()
  own_home = Path.home().resolve()
  users = []
  for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
    pid = int(cmdline.parent.name)
    if pid == os.getpid():
      continue
    try:
      raw_cmdline = cmdline.read_bytes()
      entries = (cmdline.parent / "environ").read_bytes().split(b"\\0")
    except OSError:
      continue
    parts = raw_cmdline.split(b"\\0")
    if parts and parts[-1] == b"":
      parts.pop()
    args = [os.fsdecode(part) for part in parts]
    if not _runs_provider(args, provider):
      continue
    raw_env = _env_value(entries, key)
    if provider == "agy":
      if raw_env is not None:
        resolved_env = _resolve_proc_path(pid, raw_env)
        if resolved_env is None or resolved_env != own_home:
          continue
    elif raw_env:
      continue
    users.append(pid)
  return users"""

if source.count(old) != 1:
  raise SystemExit(f"Expected exactly 1 match for old block, found {source.count(old)}")

path.write_text(source.replace(old, new, 1), encoding="utf-8")
PY
chmod 0755 /app/omarchy-agent-account-state