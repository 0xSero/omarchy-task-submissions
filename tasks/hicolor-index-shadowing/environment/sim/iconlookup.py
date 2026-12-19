"""Icon lookup as GTK and Qt do it for the hicolor theme.

Follows the freedesktop Icon Theme Specification lookup algorithm with the
toolkit behaviour that matters on a desktop:

* Base directories, in order: $XDG_DATA_HOME/icons, $HOME/.icons, each
  $XDG_DATA_DIRS entry + /icons, then any search paths an application adds
  for itself (GTK's add_search_path appends them).
* A theme is described by the FIRST <base>/<theme>/index.theme that loads.
  Index files from later base directories are not merged in.
* Only directories named in that index's Directories (or ScaledDirectories)
  key, and which have a group with an integer Size key, are searched -- but
  they are searched under every base directory.
* After the theme, unthemed icons directly inside a base directory are tried.

icon-theme.cache files are not used (none are installed here).
"""

import os

EXTENSIONS = (".png", ".svg", ".xpm")
THEME = "hicolor"


class KeyFileError(Exception):
    pass


def parse_keyfile(text):
    groups = {}
    current = None
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current = groups.setdefault(line[1:-1], {})
            continue
        if "=" not in line or current is None:
            raise KeyFileError(f"line {lineno}: {raw!r}")
        key, value = line.split("=", 1)
        current[key.strip()] = value.strip()
    return groups


def base_dirs(extra_paths=(), env=None):
    env = os.environ if env is None else env
    home = env.get("HOME", "/home/demo")
    data_home = env.get("XDG_DATA_HOME") or os.path.join(home, ".local/share")
    data_dirs = env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    dirs = [os.path.join(data_home, "icons"), os.path.join(home, ".icons")]
    dirs += [os.path.join(d, "icons") for d in data_dirs.split(":") if d]
    dirs += list(extra_paths)
    return dirs


def load_theme(bases, theme=THEME):
    """Return (index_path, [subdir dicts]) for the first loadable index."""
    for base in bases:
        path = os.path.join(base, theme, "index.theme")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                groups = parse_keyfile(fh.read())
        except (OSError, UnicodeDecodeError, KeyFileError):
            continue  # GTK moves on to the next index if this one fails to load
        head = groups.get("Icon Theme", {})
        names = []
        for key in ("Directories", "ScaledDirectories"):
            names += [n.strip() for n in head.get(key, "").split(",") if n.strip()]
        if not names:
            return path, []
        subdirs = []
        for name in names:
            group = groups.get(name)
            if group is None:
                continue
            try:
                size = int(group["Size"])
            except (KeyError, ValueError):
                continue  # GTK: "Theme directory ... has no size field"

            def num(key, default):
                try:
                    return int(group.get(key, default))
                except ValueError:
                    return default

            subdirs.append({
                "name": name,
                "size": size,
                "type": group.get("Type", "Threshold"),
                "min": num("MinSize", size),
                "max": num("MaxSize", size),
                "threshold": num("Threshold", 2),
                "scale": num("Scale", 1),
            })
        return path, subdirs
    return None, []


def _matches(d, size, scale):
    if d["scale"] != scale:
        return False
    if d["type"] == "Fixed":
        return d["size"] == size
    if d["type"] == "Scalable":
        return d["min"] <= size <= d["max"]
    return d["size"] - d["threshold"] <= size <= d["size"] + d["threshold"]


def _distance(d, size, scale):
    want = size * scale
    if d["type"] == "Fixed":
        return abs(d["size"] * d["scale"] - want)
    if d["type"] == "Scalable":
        if want < d["min"] * d["scale"]:
            return d["min"] * d["scale"] - want
        if want > d["max"] * d["scale"]:
            return want - d["max"] * d["scale"]
        return 0
    lo, hi = (d["size"] - d["threshold"]) * d["scale"], (d["size"] + d["threshold"]) * d["scale"]
    if want < lo:
        return d["min"] * d["scale"] - want
    if want > hi:
        return want - d["max"] * d["scale"]
    return 0


def _find(bases, subdir, name):
    for base in bases:
        for ext in EXTENSIONS:
            path = os.path.join(base, THEME, subdir, name + ext)
            if os.path.isfile(path):
                return path
    return None


def lookup(name, size, scale=1, extra_paths=(), env=None):
    """Return the file GTK would load for `name`, or None (missing-icon mark)."""
    bases = base_dirs(extra_paths, env)
    _, subdirs = load_theme(bases)
    for d in subdirs:
        if _matches(d, size, scale):
            hit = _find(bases, d["name"], name)
            if hit:
                return hit
    best, best_dist = None, None
    for d in subdirs:
        hit = _find(bases, d["name"], name)
        if hit:
            dist = _distance(d, size, scale)
            if best_dist is None or dist < best_dist:
                best, best_dist = hit, dist
    if best:
        return best
    for base in bases:
        for ext in EXTENSIONS:
            path = os.path.join(base, name + ext)
            if os.path.isfile(path):
                return path
    return None
